// Istaryo Ranyar, the Android app (Feature T-qyb18, named in T-236ps). Started as the Chaquopy spike, T-cx0ya.
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

// Google's Home library is not in any public repository: a folder with it, unpacked, turns the lights on
// (android/README.md#google-home). -PistaryoHomeSdk=DIR, or istaryo.homeSdk=DIR in local.properties.
val homeSdk = (providers.gradleProperty("istaryoHomeSdk").orNull ?: java.util.Properties().apply {
    rootDir.resolve("local.properties").takeIf { it.isFile }?.reader(Charsets.UTF_8)?.use { load(it) }
}.getProperty("istaryo.homeSdk"))?.takeIf { it.isNotBlank() }?.let { file(it) }
if (homeSdk != null && !homeSdk.resolve("com/google/android/gms/play-services-home").isDirectory)
    throw GradleException("istaryoHomeSdk names no folder with Google's Home library")
gradle.extra["istaryoHomeSdk"] = homeSdk != null

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        if (homeSdk != null) exclusiveContent {
            forRepository { maven { url = uri(homeSdk) } }
            filter {
                includeModule("com.google.android.gms", "play-services-home")
                includeModule("com.google.android.gms", "play-services-home-types")
            }
        }
        google()
        mavenCentral()
        exclusiveContent {
            forRepository {
                ivy {
                    url = uri("https://nodejs.org/dist")
                    patternLayout { artifact("v[revision]/[artifact](-v[revision]-[classifier]).[ext]") }
                    metadataSources { artifact() }
                }
            }
            filter { includeModule("org.nodejs", "node") }
        }
    }
}

rootProject.name = "istaryo-android"
include(":app")
