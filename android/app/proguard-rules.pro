# Chaquopy invokes these methods by name from Python. Every Kotlin object the
# app hands to Python through callAttr needs a rule here, or R8 renames its
# methods in release builds (test_android_satellite checks the list).
-keep class com.istaryo.satellite.PairKeys { public *; }
-keep class com.istaryo.satellite.DashboardAssets { public *; }
-keep class com.istaryo.satellite.AlarmHost { public *; }
-keep class com.istaryo.satellite.CloudKeys { public *; }
-keep class com.istaryo.satellite.LocalModel { public *; }

# WorkManager creates its Room database (WorkDatabase_Impl) and its input mergers
# by reflection, through their no-argument constructors. The libraries' own rules
# keep those classes but not the constructors, which R8's full mode removes: the
# release app crashed as it started and its work could not run (v1.0.0).
# gradle.properties turns full mode off; these keep the constructors either way.
-keep class * extends androidx.room.RoomDatabase { <init>(); }
-keep class * extends androidx.work.InputMerger { public <init>(); }

# ONNX Runtime's library looks its Java classes and their fields up by name, and
# the package carries no rules of its own (ADR 0653).
-keep class ai.onnxruntime.** { *; }
