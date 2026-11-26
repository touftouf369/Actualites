package app.briefdumatin

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import kotlin.concurrent.thread

/** Programme la notification quotidienne du brief. */
object BriefScheduler {
    data class Settings(val hour: Int, val minute: Int, val weekend: Boolean)

    private const val PREFS = "schedule"
    const val EXTRA_RETRY = "retry"

    fun load(ctx: Context): Settings {
        val p = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        return Settings(p.getInt("hour", 8), p.getInt("minute", 0), p.getBoolean("weekend", true))
    }

    fun save(ctx: Context, s: Settings) {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
            .putInt("hour", s.hour).putInt("minute", s.minute).putBoolean("weekend", s.weekend).apply()
        schedule(ctx)
    }

    /** Prochaine notification à l'heure choisie (en sautant le week-end si désactivé). */
    fun schedule(ctx: Context) {
        val s = load(ctx)
        val zone = ZoneId.systemDefault()
        val now = LocalDateTime.now(zone)
        var next = now.toLocalDate().atTime(s.hour, s.minute)
        if (!next.isAfter(now)) next = next.plusDays(1)
        while (!s.weekend && next.dayOfWeek in setOf(DayOfWeek.SATURDAY, DayOfWeek.SUNDAY)) next = next.plusDays(1)
        setAlarm(ctx, next.atZone(zone).toInstant().toEpochMilli(), retry = 0)
    }

    fun scheduleRetry(ctx: Context, retry: Int) {
        setAlarm(ctx, System.currentTimeMillis() + 10 * 60_000L, retry)
    }

    private fun setAlarm(ctx: Context, at: Long, retry: Int) {
        val intent = Intent(ctx, BriefAlarmReceiver::class.java).putExtra(EXTRA_RETRY, retry)
        val pi = PendingIntent.getBroadcast(
            ctx, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val am = ctx.getSystemService(AlarmManager::class.java)
        am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi)
    }
}

/** Déclenché à l'heure du brief : télécharge le résumé du jour et affiche la notification. */
class BriefAlarmReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        val retry = intent.getIntExtra(BriefScheduler.EXTRA_RETRY, 0)
        val pending = goAsync()
        thread {
            try {
                val brief = runCatching { fetchLatest() }.getOrNull()
                val isToday = brief?.optString("date") == LocalDate.now().toString()
                if (!isToday && retry < 4) {
                    // Le brief n'est pas encore prêt : on réessaie dans 10 minutes.
                    BriefScheduler.scheduleRetry(ctx, retry + 1)
                } else {
                    notify(ctx, brief)
                    BriefScheduler.schedule(ctx)
                }
            } finally {
                pending.finish()
            }
        }
    }

    private fun fetchLatest(): JSONObject {
        val conn = URL(BuildConfig.SITE_URL + "data/latest.json?t=" + System.currentTimeMillis())
            .openConnection() as HttpURLConnection
        conn.connectTimeout = 15_000
        conn.readTimeout = 15_000
        return JSONObject(conn.inputStream.bufferedReader().use { it.readText() })
    }

    private fun notify(ctx: Context, brief: JSONObject?) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL, "Brief du matin", NotificationManager.IMPORTANCE_DEFAULT)
        )
        val titles = mutableListOf<String>()
        brief?.optJSONArray("top")?.let { top ->
            for (i in 0 until top.length()) titles += top.getJSONObject(i).optString("title")
        }
        val minutes = brief?.optInt("reading_minutes") ?: 0
        val title = if (minutes > 0) "Votre brief est prêt · $minutes min" else "Votre brief du matin"
        val text = titles.firstOrNull() ?: "Ouvrez l'appli pour lire l'essentiel du jour."
        val open = PendingIntent.getActivity(
            ctx, 0, Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val n = Notification.Builder(ctx, CHANNEL)
            .setSmallIcon(R.drawable.ic_sun)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(Notification.BigTextStyle().bigText(
                if (titles.isEmpty()) text else titles.joinToString("\n") { "• $it" }
            ))
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        runCatching { nm.notify(1, n) }
    }

    companion object { private const val CHANNEL = "brief" }
}

/** Reprogramme la notification après un redémarrage ou une mise à jour de l'appli. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) = BriefScheduler.schedule(ctx)
}
