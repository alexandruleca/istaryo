# Chaquopy invokes these methods by name from Python. Every Kotlin object the
# app hands to Python through callAttr needs a rule here, or R8 renames its
# methods in release builds (test_android_satellite checks the list).
-keep class com.istaryo.satellite.PairKeys { public *; }
-keep class com.istaryo.satellite.DashboardAssets { public *; }
-keep class com.istaryo.satellite.AlarmHost { public *; }
-keep class com.istaryo.satellite.CloudKeys { public *; }
