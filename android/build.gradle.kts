// The Android plugin brings an older Kotlin of its own; Google's Home library needs 2.4 (ADR 0645).
buildscript {
    dependencies { classpath("org.jetbrains.kotlin:kotlin-gradle-plugin:2.4.0") }
}
plugins {
    id("com.android.application") version "9.2.1" apply false
    id("com.chaquo.python") version "17.2.0" apply false
}
