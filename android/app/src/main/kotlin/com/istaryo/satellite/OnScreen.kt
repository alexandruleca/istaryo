package com.istaryo.satellite

import android.app.Activity
import android.app.Application
import android.os.Bundle

/** Tells [came] when Ranyar comes on screen, and [left] when nothing of Ranyar shows any more: the person went to another app or the home screen, or the
 * screen went off. Ranyar's own camera for a share code counts as Ranyar, and so does an activity Android makes anew. */
internal class OnScreen(private val came: () -> Unit = {}, private val left: () -> Unit) {
    private var shown = 0

    val visible get() = shown > 0

    fun started() { if (shown++ == 0) came() }

    fun stopped(comesBack: Boolean) {
        shown--
        if (shown == 0 && !comesBack) left()
    }

    fun watch(app: Application) = app.registerActivityLifecycleCallbacks(object : Application.ActivityLifecycleCallbacks {
        override fun onActivityStarted(activity: Activity) = started()
        override fun onActivityStopped(activity: Activity) = stopped(activity.isChangingConfigurations)
        override fun onActivityCreated(activity: Activity, state: Bundle?) {}
        override fun onActivityResumed(activity: Activity) {}
        override fun onActivityPaused(activity: Activity) {}
        override fun onActivitySaveInstanceState(activity: Activity, state: Bundle) {}
        override fun onActivityDestroyed(activity: Activity) {}
    })
}
