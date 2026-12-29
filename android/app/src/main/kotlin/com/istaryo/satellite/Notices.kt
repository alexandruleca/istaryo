package com.istaryo.satellite

import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** What tells one notification of the app from another. */
internal data class NoticeId(val tag: String, val id: Int)

/** Notifications of one kind whose text only the unlocked device shows, whatever Android's own settings allow (ADR 0694).
 *
 * Each text goes out as a secret notification, which Android itself keeps off the lock screen, and one short line stands
 * beside them that shows there too. Both stay up together: Android tells an app in the background neither that the device
 * locked nor that it was unlocked, so Ranyar could not put one in the other's place in time. */
internal class Notices<T>(val shade: Shade<T>) {
    /** Where they show: one channel of the device's notifications. */
    interface Shade<T> {
        val locked: Boolean
        /** How much the channel may do, which is the person's choice once they changed it. Makes the channel first. */
        fun importance(): Int?
        /** The texts that show now. */
        fun texts(): Set<NoticeId>
        fun text(at: NoticeId, text: T, sounds: Boolean)
        fun short(text: T, sounds: Boolean)
        fun cancel(at: NoticeId)
        fun cancelShort()
    }

    /** The one that can be read now is the one that sounds: over a locked screen, the short line.
     * [once]: while the same one stands, nothing changes and nothing sounds. */
    @Synchronized fun post(at: NoticeId, once: Boolean = false, text: T, short: T) {
        if (once && at in shade.texts()) return
        val locked = shade.locked
        shade.text(at, text, sounds = !locked)
        shade.short(short, sounds = locked)
    }

    /** Takes back those [gone], and the short line with the last text. Without any, only the short line once it stands
     * for nothing: the person opened or swiped away the last one. */
    @Synchronized fun cancel(gone: Set<NoticeId> = emptySet()) {
        val left = shade.texts() - gone  // Read first: Android takes one back only after a moment.
        gone.forEach(shade::cancel)
        if (left.isEmpty()) shade.cancelShort()
    }
}

/** The notifications of one [channel] on this device, in a group of their own. */
internal class ChannelShade(private val context: Context, private val channel: String, private val name: String) :
    Notices.Shade<Notification.Builder> {
    private val manager = context.getSystemService(NotificationManager::class.java)

    override val locked get() = context.getSystemService(KeyguardManager::class.java).isDeviceLocked

    override fun importance(): Int? {
        manager.createNotificationChannel(NotificationChannel(channel, name, NotificationManager.IMPORTANCE_HIGH))
        return manager.getNotificationChannel(channel)?.importance
    }

    override fun texts() = manager.activeNotifications
        .filter { it.notification.channelId == channel && it.tag != null && it.tag != channel }
        .map { NoticeId(it.tag, it.id) }.toSet()

    override fun text(at: NoticeId, text: Notification.Builder, sounds: Boolean) =
        manager.notify(at.tag, at.id, grouped(text, sounds).setVisibility(Notification.VISIBILITY_SECRET).setSortKey("text")
            .setDeleteIntent(NoticeReceiver.dismissed(context, channel)).build())

    override fun short(text: Notification.Builder, sounds: Boolean) {
        manager.notify(channel, SHORT, grouped(text, sounds).setVisibility(Notification.VISIBILITY_PUBLIC).setSortKey("short").build())
        // Android shows several of a group as one, under this.
        manager.notify(channel, GROUP, text.setGroupSummary(true).setGroupAlertBehavior(Notification.GROUP_ALERT_CHILDREN).build())
    }

    override fun cancel(at: NoticeId) = manager.cancel(at.tag, at.id)

    override fun cancelShort() {
        manager.cancel(channel, SHORT)
        manager.cancel(channel, GROUP)
    }

    private fun grouped(text: Notification.Builder, sounds: Boolean) = text.setGroup(channel)
        .setGroupAlertBehavior(if (sounds) Notification.GROUP_ALERT_CHILDREN else Notification.GROUP_ALERT_SUMMARY)

    private companion object {
        const val SHORT = 12
        const val GROUP = 13
    }
}

/** The person swiped a text away: the short line goes with the last, and the floating button counts again. */
class NoticeReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        with(context.app) { if (intent.action == Push.NEEDS) needs else reminders }.cancel()
        OrbService.refresh()
    }

    companion object {
        fun dismissed(context: Context, channel: String): PendingIntent = PendingIntent.getBroadcast(context, 0,
            Intent(context, NoticeReceiver::class.java).setAction(channel), PendingIntent.FLAG_IMMUTABLE)
    }
}
