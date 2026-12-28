package com.istaryo.satellite

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.graphics.drawable.Icon
import android.net.Uri
import android.os.Build
import android.util.Log
import java.util.TimeZone
import java.util.concurrent.atomic.AtomicBoolean
import org.json.JSONObject

/** One alert waiting for the person, as the bridge's alarms() reports it.
 * [by] names the agent that set it; empty for the person's own. */
internal data class Alert(val id: String, val entry: String, val title: String, val text: String, val by: String,
                          val snooze: Boolean, val ring: Long, val new: Boolean)

/** What the schedule's state asks of Android: when the one alarm rings,
 * which alerts to notify, and which notifications to take back because
 * their alert is done or gone, on this device or another (ADR 0524). */
internal data class AlarmPlan(val next: Long?, val post: List<Alert>, val cancel: Set<String>) {
    /** Post each new alert, then report those posted, each alert's id and
     * its ring, so the bridge counts them as shown. One not posted, because
     * the process ended first or its post failed, stays new for the next read.
     * Android drops a post without an error while the app's notifications are
     * off ([enabled] false) or the Reminders channel's [importance] is
     * IMPORTANCE_NONE (or it has no channel): then none is posted or reported,
     * and each stays new until a read once notifications are allowed. */
    fun postEach(enabled: Boolean, importance: Int?, notify: (Alert) -> Unit, shown: (Map<String, Long>) -> Unit) {
        if (!enabled || importance == null || importance == NotificationManager.IMPORTANCE_NONE) return
        val posted = linkedMapOf<String, Long>()
        try {
            post.forEach { notify(it); posted[it.id] = it.ring }
        } finally {
            if (posted.isNotEmpty()) shown(posted)
        }
    }

    companion object {
        fun of(state: JSONObject, showing: Set<String>): AlarmPlan {
            val list = state.getJSONArray("alerts")
            val alerts = (0 until list.length()).map { list.getJSONObject(it) }.map {
                Alert(it.getString("id"), it.getString("entry"), it.getString("title"), it.getString("text"), it.getString("by"),
                    it.getBoolean("snooze"), it.getLong("ring"), it.getBoolean("new"))
            }
            val waiting = alerts.map { it.id }.toSet()
            // One swiped away is notified again only when its alert rings again.
            return AlarmPlan(if (state.isNull("next")) null else state.getLong("next"),
                alerts.filter { it.new }, showing - waiting)
        }
    }
}

/** Python's schedule calls changed() on every change, a synced one included;
 * the alarm and notifications follow on a thread of their own. */
class AlarmHost(private val context: Context) {
    private val queued = AtomicBoolean()

    fun changed() {
        if (!queued.compareAndSet(false, true)) return
        Satellite.background.execute {
            queued.set(false)
            try {
                Alarms.refresh(context)
            } catch (error: Exception) {
                Log.w("Istaryo", "Reminders could not be read (${error.javaClass.simpleName})")
            }
        }
    }
}

/** The schedule decides; Android rings one exact alarm at its next wake
 * and shows each alert as a notification with Done and Snooze (ADR 0524).
 * Call these on Satellite.background. */
internal object Alarms {
    const val FIRE = "com.istaryo.satellite.FIRE"
    const val DONE = "com.istaryo.satellite.DONE"
    const val SNOOZE = "com.istaryo.satellite.SNOOZE"
    const val ENTRY = "entry"
    private const val CHANNEL = "reminders"
    private const val ALERT = 10

    /** Read the schedule, firing what is due first, and bring Android in step. */
    fun refresh(context: Context, fire: Boolean = false) =
        apply(context, Satellite.python(context).callAttr("alarms", fire).toString())

    /** Done or snoozed from a notification; the other devices hear at the next exchange. */
    fun act(context: Context, entry: String, action: String) {
        apply(context, Satellite.python(context).callAttr("alert_action", entry, action).toString())
        Exchange.soon(context)
    }

    private fun apply(context: Context, state: String) {
        val notifications = context.getSystemService(NotificationManager::class.java)
        val showing = notifications.activeNotifications.filter { it.id == ALERT && it.tag != null }.map { it.tag }.toSet()
        val plan = AlarmPlan.of(JSONObject(state), showing)
        arm(context, plan.next)
        plan.cancel.forEach { notifications.cancel(it, ALERT) }
        if (plan.post.isEmpty()) return
        notifications.createNotificationChannel(NotificationChannel(CHANNEL, "Reminders", NotificationManager.IMPORTANCE_HIGH))
        // Read after creating the channel: the person's choice for it outlives that call.
        plan.postEach(notifications.areNotificationsEnabled(), notifications.getNotificationChannel(CHANNEL)?.importance,
            notify = { notifications.notify(it.id, ALERT, notification(context, it)) },
            shown = {
                Satellite.python(context).callAttr("alerts_shown", JSONObject(it).toString())
                Log.i("Istaryo", "Reminder alerts shown: ${it.size}")
            })
    }

    private fun arm(context: Context, at: Long?) {
        val manager = context.getSystemService(AlarmManager::class.java)
        val ring = PendingIntent.getBroadcast(context, 0, Intent(context, AlarmReceiver::class.java).setAction(FIRE),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        if (at == null) return manager.cancel(ring)
        // USE_EXACT_ALARM from Android 13, SCHEDULE_EXACT_ALARM below; inexact if the person took it away.
        if (Build.VERSION.SDK_INT < 31 || manager.canScheduleExactAlarms()) {
            manager.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, ring)
        } else {
            manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, ring)
        }
    }

    private fun notification(context: Context, alert: Alert): Notification {
        fun action(name: String, label: String): Notification.Action {
            val intent = Intent(context, AlarmReceiver::class.java).setAction(name)
                .setData(Uri.fromParts("istaryo-alert", alert.id, null)).putExtra(ENTRY, alert.entry)
            val pending = PendingIntent.getBroadcast(context, 0, intent,
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            return Notification.Action.Builder(null as Icon?, label, pending).build()
        }
        val open = PendingIntent.getActivity(context, 0, Intent(context, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE)
        // What the reminder says stays off the lock screen.
        val hidden = Notification.Builder(context, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_popup_reminder)
            .setContentTitle("Istaryo")
            .setContentText("Reminder")
            .build()
        return Notification.Builder(context, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_popup_reminder)
            .setContentTitle(alert.title)
            .setContentText(alert.text)
            .setCategory(Notification.CATEGORY_REMINDER)
            .setVisibility(Notification.VISIBILITY_PRIVATE)
            .setPublicVersion(hidden)
            .setContentIntent(open)
            .addAction(action(DONE, "Done"))
            .apply { if (alert.by.isNotEmpty()) setSubText("Set by ${alert.by}") }
            .apply { if (alert.snooze) addAction(action(SNOOZE, "Snooze 10 min")) }
            .build()
    }
}

/** The alarm rang, or the person tapped Done or Snooze. */
class AlarmReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext
        val entry = intent.getStringExtra(Alarms.ENTRY)
        val result = goAsync()
        Satellite.background.execute {
            try {
                when (intent.action) {
                    Alarms.FIRE -> Alarms.refresh(app, fire = true)
                    Alarms.DONE -> if (entry != null) Alarms.act(app, entry, "done")
                    Alarms.SNOOZE -> if (entry != null) Alarms.act(app, entry, "snooze")
                }
            } catch (error: Exception) {
                Log.w("Istaryo", "Reminder could not be handled (${error.javaClass.simpleName})")
            } finally {
                result.finish()
            }
        }
    }
}

/** Alarms and the floating button do not survive a restart or an update of the app: set the next one again, and show it. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED && intent.action != Intent.ACTION_MY_PACKAGE_REPLACED) return
        val app = context.applicationContext
        Orb.start(app, boot = true)
        val result = goAsync()
        Satellite.background.execute {
            try {
                Alarms.refresh(app)
            } catch (error: Exception) {
                Log.w("Istaryo", "Reminders could not be set (${error.javaClass.simpleName})")
            } finally {
                result.finish()
            }
        }
    }
}

/** The phone changed its time zone, by travel or by hand: Python takes the new
 * zone and moves the reminders that keep a time of day, then the alarm is set
 * again (ADR 0589). Android starts the process for this when it is not running. */
class ZoneReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_TIMEZONE_CHANGED) return
        val app = context.applicationContext
        val zone = intent.getStringExtra(Intent.EXTRA_TIMEZONE) ?: TimeZone.getDefault().id
        val result = goAsync()
        Satellite.background.execute {
            try {
                Satellite.python(app).callAttr("set_zone", zone)
                Alarms.refresh(app)
            } catch (error: Exception) {
                Log.w("Istaryo", "Reminders could not follow the time zone (${error.javaClass.simpleName})")
            } finally {
                result.finish()
            }
        }
    }
}
