import com.github.gradle.node.npm.task.NpmTask
import java.net.URI
import java.security.MessageDigest
import java.util.Properties
import org.gradle.process.ExecOperations

// The Android app: a Kotlin shell around Istaryo's own Python sync core,
// embedded with Chaquopy (decision 2 of Feature T-qyb18, settled by the
// spike T-cx0ya; see docs/evidence/2026-12-19-android-spike.md).
plugins {
    id("com.android.application")
    id("com.chaquo.python")
    id("com.github.node-gradle.node") version "7.1.0"
}

// A clean APK checkout has no dashboard export. The release container
// needs no global Node installation, and no signing credentials enter npm.
val repoRoot = rootDir.parentFile
val ui = repoRoot.resolve("imprint/ui")
node {
    version.set("22.23.5")
    download.set(true)
    distBaseUrl.set(null as String?) // The distribution repository lives in settings.gradle.kts.
    nodeProjectDir.set(ui)
    npmInstallCommand.set("ci")
}

val exportDashboard = tasks.register<NpmTask>("exportDashboard") {
    dependsOn("npmInstall")
    args.set(listOf("run", "build"))
    environment.putAll(mapOf("NEXT_TELEMETRY_DISABLED" to "1", "CIRCLE_NODE_TOTAL" to "3"))
    inputs.files(fileTree(ui) {
        include("src/**", "public/**", "*.json", "*.ts", "*.mjs")
        exclude("next-env.d.ts")
    })
    outputs.dir(ui.resolve("out"))
}

// Expose only the phone route and its immutable bundles. Declare the output
// through the variant API so packaging and lint both wait for the export.
abstract class DashboardAssetsTask : DefaultTask() {
    @get:InputDirectory abstract val export: DirectoryProperty
    @get:OutputDirectory abstract val output: DirectoryProperty
    @get:Inject abstract val files: FileSystemOperations

    @TaskAction fun copyDashboard() {
        check(export.file("satellite/index.html").get().asFile.isFile) { "Run make dashboard-build first" }
        files.sync {
            from(export) { include("satellite/index.html", "satellite/echo/index.html") }
            // aapt omits directories starting with an underscore. DashboardAssets
            // maps Next's public /_next/static/... addresses to static/... here.
            from(export.dir("_next")) { include("static/**"); exclude("**/*.map") }
            // Echo's looks, for a spoken conversation, with their licences.
            from(export) { include("models/*.glb", "models/*.md", "models/*.txt") }
            into(output)
        }
    }
}

androidComponents.onVariants { variant ->
    val dashboard = tasks.register<DashboardAssetsTask>("syncDashboardFor${variant.name.replaceFirstChar { it.uppercase() }}") {
        dependsOn(exportDashboard)
        export.set(ui.resolve("out"))
    }
    variant.sources.assets?.addGeneratedSourceDirectory(dashboard, DashboardAssetsTask::output)
}

// Whether settings.gradle.kts was given Google's Home library, which only src/home uses (ADR 0645).
val homeSdk = gradle.extra["istaryoHomeSdk"] as Boolean

val onnxRuntime = "1.23.2"

dependencies {
    implementation("androidx.activity:activity:1.9.0")
    implementation("androidx.work:work-runtime:2.9.1")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
    // Push (ADR 0513): FCM when the build has a Firebase config, UnifiedPush otherwise.
    implementation("com.google.firebase:firebase-messaging:25.0.1")
    implementation("org.unifiedpush.android:connector:3.3.6")
    // Google Play services bring Fragment 1.1, older than the Activity Result API the scanner needs.
    implementation("androidx.fragment:fragment:1.8.9")
    if (homeSdk) {
        implementation("com.google.android.gms:play-services-home:17.12.0")
        implementation("com.google.android.gms:play-services-home-types:17.12.0")
        // Google's library names 1.7.3 but calls what came with 1.11.0: with less, connecting a home closes the app.
        implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.11.0")
    }
    // Echo's own voices (ADR 0653). From 1.29 on it reports to Microsoft as the app starts, so not that or later.
    implementation("com.microsoft.onnxruntime:onnxruntime-android:$onnxRuntime")
    testImplementation("junit:junit:4.13.2")
    // The same library for this computer, so that the voices' tests need no device.
    testImplementation("com.microsoft.onnxruntime:onnxruntime:$onnxRuntime")
    // android.jar's org.json is a stub on the JVM; push notices, release lists and the alarm plan are JSON.
    testImplementation("org.json:json:20240303")
}

// The engine of the model on this device (ADR 0646): llama.cpp's own build for Snapdragon,
// pinned by its SHA-256. Its server runs as a program, so it is packaged as a library.
abstract class ModelEngineTask : DefaultTask() {
    @get:Input abstract val address: Property<String>
    @get:Input abstract val sha256: Property<String>
    @get:Input @get:Optional abstract val strip: Property<String>
    @get:Internal abstract val archive: RegularFileProperty
    @get:OutputDirectory abstract val output: DirectoryProperty
    @get:Inject abstract val files: FileSystemOperations
    @get:Inject abstract val archives: ArchiveOperations
    @get:Inject abstract val processes: ExecOperations

    private fun digest(file: File) = MessageDigest.getInstance("SHA-256").let { sum ->
        file.inputStream().use { input ->
            val buffer = ByteArray(1 shl 16)
            while (true) { val read = input.read(buffer); if (read < 0) break; sum.update(buffer, 0, read) }
        }
        sum.digest().joinToString("") { "%02x".format(it) }
    }

    @TaskAction fun fetch() {
        val kept = archive.get().asFile
        if (!kept.isFile || digest(kept) != sha256.get()) {
            kept.parentFile.mkdirs()
            URI(address.get()).toURL().openStream().use { input -> kept.outputStream().use { input.copyTo(it) } }
            val got = digest(kept)
            if (got != sha256.get()) {
                kept.delete()
                throw GradleException("The model engine's SHA-256 is $got, not ${sha256.get()}")
            }
        }
        files.sync {
            from(archives.tarTree(archives.gzip(kept))) {
                include("*/bin/llama-server", "*/lib/libllama-server-impl.so", "*/lib/libllama-common.so", "*/lib/libllama.so", "*/lib/libmtmd.so")
                include("*/lib/libggml.so", "*/lib/libggml-base.so", "*/lib/libggml-cpu.so", "*/lib/libggml-hexagon.so", "*/lib/libggml-htp-*.so")
                // The server names these two as its own libraries, though Ranyar uses neither.
                include("*/lib/libggml-opencl.so", "*/lib/libggml-rpc.so")
                eachFile { path = "arm64-v8a/" + if (name == "llama-server") "libllama-server.so" else name }
                includeEmptyDirs = false
            }
            into(output)
        }
        val libraries = output.get().dir("arm64-v8a").asFile.listFiles().orEmpty()
        check(libraries.size == LIBRARIES) { "The model engine has ${libraries.size} files, not $LIBRARIES" }
        val tool = strip.orNull ?: return logger.warn("No NDK: the model engine keeps its debug symbols, and the APK is about 60 MB larger")
        // libggml-htp-* runs on the AI chip, not the processor, and comes without symbols.
        libraries.filterNot { it.name.startsWith("libggml-htp-") }.forEach { processes.exec { commandLine(tool, "--strip-unneeded", it.path) } }
    }

    private companion object { const val LIBRARIES = 16 }
}

val modelEngine = tasks.register<ModelEngineTask>("modelEngine") {
    val build = "b13728"
    address.set("https://github.com/ggml-org/llama.cpp/releases/download/$build/llama-$build-bin-android-arm64-snapdragon.tar.gz")
    sha256.set("ab786e661418384977548961f972be4d3cdb80e8bbcd35510d9396c7da9d5a1f")
    archive.set(layout.buildDirectory.file("model-engine/llama-$build.tar.gz"))
    androidComponents.sdkComponents.sdkDirectory.get().asFile.resolve("ndk").listFiles().orEmpty()
        .map { it.resolve("toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-strip") }.filter { it.canExecute() }
        .maxByOrNull { it.path }?.let { strip.set(it.path) }
}
androidComponents.onVariants(androidComponents.selector().withFlavor("abi" to "arm64")) { variant ->
    variant.sources.jniLibs?.addGeneratedSourceDirectory(modelEngine, ModelEngineTask::output)
}

// Python that nothing on the phone can reach, with the reasons: scripts/android_python.py (ADR 0707).
val pythonLeftOut = rootProject.file("python-left-out.txt")

// Include Python and the built-in skills, never the dashboard's Node modules, and
// the scripts the phone adds to a deck's and a canvas's frames (ADR 0553).
val istaryoPython = tasks.register<Sync>("syncIstaryoPython") {
    val leftOut = pythonLeftOut.readLines().map(String::trim).filter { it.isNotEmpty() && !it.startsWith("#") }
    inputs.file(pythonLeftOut)
    from(repoRoot.resolve("imprint")) {
        include("**/*.py", "builtin_skills/**/*.md", "artifacts/deck.js", "artifacts/canvas.js")
        exclude("ui/**", "**/__pycache__/**")
        exclude(leftOut)
    }
    doLast { logger.lifecycle("Left ${leftOut.size} Python modules out of the app (android/python-left-out.txt)") }
    into(layout.buildDirectory.dir("generated/istaryo-python/imprint"))
}

// A release's version, which the release job passes; scripts/android_release.py
// computes the code (docs/building.md#android-app). A local build without them
// is 0.0.0-local with code 1, below every release.
val releaseVersionName = findProperty("istaryoVersionName") as String?
val releaseVersionCode = (findProperty("istaryoVersionCode") as String?)?.let {
    it.toIntOrNull()?.takeIf { code -> code in 1..2_100_000_000 }
        ?: throw GradleException("istaryoVersionCode must be a whole number from 1 to 2100000000, not '$it'")
}
if ((releaseVersionName == null) != (releaseVersionCode == null)) {
    throw GradleException("Pass istaryoVersionName and istaryoVersionCode together")
}

// FCM's client values for com.istaryo.satellite, read at build time from a git-ignored
// google-services.json (ADR 0520): -PistaryoFirebaseConfig=FILE, as the release job
// passes it, or istaryo.firebaseConfig=FILE in local.properties. Without one the app
// builds with FCM off and receives push through UnifiedPush, or polls.
val localProperties = Properties().apply {
    rootDir.resolve("local.properties").takeIf { it.isFile }?.reader(Charsets.UTF_8)?.use { load(it) }
}
val firebaseConfig = ((findProperty("istaryoFirebaseConfig") as String?)
    ?: localProperties.getProperty("istaryo.firebaseConfig"))?.takeIf { it.isNotBlank() }?.let { file(it) }

@Suppress("UNCHECKED_CAST")
fun firebaseClient(config: File): Map<String, String> {
    if (!config.isFile) throw GradleException("istaryoFirebaseConfig names no file")
    // The messages never quote a value from the file.
    val json = groovy.json.JsonSlurper().parse(config, "UTF-8") as Map<String, Any?>
    val project = json["project_info"] as? Map<String, Any?> ?: throw GradleException("The Firebase config has no project_info")
    val client = (json["client"] as? List<Map<String, Any?>>).orEmpty().firstOrNull {
        val info = it["client_info"] as? Map<String, Any?>
        (info?.get("android_client_info") as? Map<String, Any?>)?.get("package_name") == "com.istaryo.satellite"
    } ?: throw GradleException("The Firebase config has no Android app com.istaryo.satellite")
    val values = mapOf(
        "FIREBASE_APP_ID" to (client["client_info"] as Map<String, Any?>)["mobilesdk_app_id"],
        "FIREBASE_API_KEY" to ((client["api_key"] as? List<Map<String, Any?>>)?.firstOrNull())?.get("current_key"),
        "FIREBASE_PROJECT_ID" to project["project_id"],
        "FIREBASE_SENDER_ID" to project["project_number"],
    )
    return values.mapValues { (name, value) ->
        (value as? String)?.takeIf { Regex("[A-Za-z0-9:._-]{1,200}").matches(it) }
            ?: throw GradleException("The Firebase config has no usable $name")
    }
}
val firebase = firebaseConfig?.let(::firebaseClient).orEmpty()

// The push gateway goes with the Firebase project whose tokens it forwards. A build
// with its own project names its own gateway; a debug build may name a local one.
val pushGateway = (findProperty("istaryoPushGateway") as String?) ?: "https://push.quentistaryo.com"
// Updates come from the public repository's releases. Only a debug build may read
// them from elsewhere, such as a local stand-in for the update checks (android/README.md).
val releasesApi = "https://api.github.com/repos/alexandruleca/istaryo"
val debugReleasesApi = (findProperty("istaryoDebugReleasesApi") as String?) ?: releasesApi
fun quoted(value: String): String {
    require(Regex("[A-Za-z0-9:/._-]*").matches(value)) { "Build value with unexpected characters" }
    return "\"$value\""
}

android {
    namespace = "com.istaryo.satellite"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.istaryo.satellite"
        minSdk = 30  // BiometricPrompt with DEVICE_CREDENTIAL alone
        targetSdk = 36
        versionCode = releaseVersionCode ?: 1
        versionName = releaseVersionName ?: "0.0.0-local"
        for (name in listOf("FIREBASE_APP_ID", "FIREBASE_API_KEY", "FIREBASE_PROJECT_ID", "FIREBASE_SENDER_ID")) {
            buildConfigField("String", name, quoted(firebase[name] ?: ""))
        }
        buildConfigField("String", "PUSH_GATEWAY", quoted(pushGateway))
    }

    buildFeatures { buildConfig = true }

    sourceSets.getByName("main").kotlin.directories.add(if (homeSdk) "src/home/kotlin" else "src/nohome/kotlin")

    // One APK per ABI: x86_64 runs on the emulator, arm64-v8a is the target.
    flavorDimensions += "abi"
    productFlavors {
        create("arm64") {
            dimension = "abi"
            ndk { abiFilters += "arm64-v8a" }
        }
        create("x86_64") {
            dimension = "abi"
            ndk { abiFilters += "x86_64" }
        }
    }

    buildTypes {
        debug {
            buildConfigField("String", "RELEASES_API", quoted(debugReleasesApi))
        }
        release {
            buildConfigField("String", "RELEASES_API", quoted(releasesApi))
            isMinifyEnabled = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            // The release job builds it unsigned and signs it with apksigner outside
            // Gradle, so the release key never reaches the build (ADR 0517). A local
            // release build keeps the debug key, so it installs on a test phone.
            signingConfig = if (findProperty("istaryoUnsignedRelease") == "true") null else signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    // -PistaryoVoiceModel=DIR: the voices' tests also run with the real model (android/README.md#echos-voices).
    testOptions.unitTests.all { test ->
        (findProperty("istaryoVoiceModel") as String?)?.let { test.systemProperty("istaryo.voiceModel", file(it).path) }
    }

    packaging {
        // Android unpacks the native libraries as it installs the app: the model's engine is a
        // program, which cannot start from inside an APK (ADR 0646). The APK is smaller for it.
        jniLibs { useLegacyPackaging = true; keepDebugSymbols += "**/libggml-htp-*.so" }
    }
}

chaquopy {
    defaultConfig {
        version = "3.13"
        extractPackages("imprint.builtin_skills")
        // origin.py reads deck.js and canvas.js beside itself.
        extractPackages("imprint.artifacts")
        // buildPython: a python3.13 on PATH (Chaquopy finds it), or -PbuildPython=/path/to/python3.13.
        (findProperty("buildPython") as String?)?.let { buildPython(it) }
        pip {
            // What the sync core imports beyond the standard library: SPAKE2 and
            // AES-GCM/HKDF (cryptography, from Chaquopy's Android wheels) and the
            // relay's WebSocket. Nothing that pulls Qdrant, numpy or llama.cpp.
            install("cryptography==42.0.8")
            install("spake2==0.9")
            install("websockets==17.3")
            install("PyYAML==6.0.3")
            // The IANA zones reminders repeat in (ADR 0524); Android's own are not in zoneinfo's format.
            install("tzdata==2026.5")
        }
    }
    sourceSets {
        getByName("main") {
            srcDir(istaryoPython.map { it.destinationDir.parentFile })
        }
    }
}

// Chaquopy's merge tasks read the copied package.
tasks.configureEach {
    if (name.startsWith("merge") && name.endsWith("PythonSources")) {
        dependsOn(istaryoPython)
    }
}
