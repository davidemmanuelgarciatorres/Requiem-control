package booths.android

import android.Manifest
import android.app.AlarmManager
import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.core.content.edit
import androidx.work.Configuration
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import booths.ApiException
import booths.BoothsClient
import booths.Reminder
import booths.boothsJson
import java.time.Instant
import java.util.concurrent.TimeUnit
import kotlin.math.abs

class BoothsApp : Application(), Configuration.Provider {
    override val workManagerConfiguration get() = Configuration.Builder().build()

    override fun onCreate() {
        super.onCreate()
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel(Notices.REMINDERS, "Recordatorios", NotificationManager.IMPORTANCE_HIGH))
        manager.createNotificationChannel(NotificationChannel(Notices.GENERAL, "Avisos de BOOTHS", NotificationManager.IMPORTANCE_DEFAULT))
        manager.createNotificationChannel(NotificationChannel(Notices.LISTENING, "Escuchando «Booths»", NotificationManager.IMPORTANCE_LOW))
        if (Store(this).run { session != null && !asleep }) SyncWorker.schedule(this)
        Hands.checkLost(this) // tras un cierre forzado, esta es la primera ocasión de enterarse
    }
}

object Notices {
    const val REMINDERS = "recordatorios"
    const val GENERAL = "avisos"
    const val LISTENING = "escucha"
    fun allowed(c: Context) = NotificationManagerCompat.from(c).areNotificationsEnabled() &&
        (Build.VERSION.SDK_INT < 33 || ContextCompat.checkSelfPermission(c, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED)

    /** false si el usuario tiene las notificaciones apagadas: quien llama debe decirlo, no fingir que avisó. */
    fun show(c: Context, channel: String, id: Int, title: String, body: String, target: Intent = Intent(c, MainActivity::class.java)): Boolean {
        if (!allowed(c)) return false
        val open = PendingIntent.getActivity(c, 0, target, PendingIntent.FLAG_IMMUTABLE)
        val n = NotificationCompat.Builder(c, channel).setSmallIcon(R.drawable.ic_notice).setColor(0xFF4FD8EB.toInt()).setContentTitle(title)
            .setContentText(body).setStyle(NotificationCompat.BigTextStyle().bigText(body)).setContentIntent(open).setAutoCancel(true)
            .setPriority(if (channel == REMINDERS) NotificationCompat.PRIORITY_HIGH else NotificationCompat.PRIORITY_DEFAULT).build()
        return try { NotificationManagerCompat.from(c).notify(id, n); true } catch (_: SecurityException) { false }
    }
}

/** Copia local de los recordatorios: suenan aunque el servidor esté apagado o no haya red. */
object Reminders {
    fun exactAllowed(c: Context) = Build.VERSION.SDK_INT < 31 || c.getSystemService(AlarmManager::class.java).canScheduleExactAlarms()

    private fun intent(c: Context, id: String, text: String = "") = PendingIntent.getBroadcast(
        c, 0, Intent(c, ReminderReceiver::class.java).setData(Uri.parse("booths:$id")).putExtra("text", text),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )
    private fun saved(store: Store): List<Reminder> =
        runCatching { boothsJson.decodeFromString<List<Reminder>>(store.prefs.getString("alarms", "[]")!!) }.getOrDefault(emptyList())

    fun sync(c: Context, store: Store, reminders: List<Reminder>) {
        val manager = c.getSystemService(AlarmManager::class.java)
        val wanted = reminders.filter { it.status == "activo" }
        saved(store).filter { old -> wanted.none { it.id == old.id } }.forEach { manager.cancel(intent(c, it.id)) }
        store.prefs.edit { putString("alarms", boothsJson.encodeToString(wanted)) }
        arm(c, store)
    }
    fun arm(c: Context, store: Store) {
        if (store.asleep) return
        val manager = c.getSystemService(AlarmManager::class.java)
        for (r in saved(store)) {
            val at = runCatching { Instant.parse(r.dueAt).toEpochMilli() }.getOrNull() ?: continue
            if (at <= System.currentTimeMillis()) continue
            // Sin el permiso de alarmas exactas Android puede retrasarlo unos minutos; la pantalla de Ajustes lo explica.
            if (exactAllowed(c)) manager.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, intent(c, r.id, r.text))
            else manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, intent(c, r.id, r.text))
        }
    }
    fun clear(c: Context, store: Store) {
        val manager = c.getSystemService(AlarmManager::class.java)
        saved(store).forEach { manager.cancel(intent(c, it.id)) }
    }

    /** Avisos del servidor que aún no se han visto aquí. Los recordatorios que ya sonaron en local no se repiten. */
    suspend fun pullNotices(c: Context, store: Store, client: BoothsClient, show: (String, String) -> Unit) {
        val last = client.status().lastNotification
        val seen = store.prefs.getLong("seen", -1)
        if (seen in 0 until last) for (n in client.notifications(seen)) {
            val fired = n.ref?.let { store.prefs.getLong("fired.$it", 0) } ?: 0
            val made = runCatching { Instant.parse(n.createdAt).toEpochMilli() }.getOrDefault(0)
            if (n.kind != "recordatorio" || abs(made - fired) > 10 * 60_000) show(n.title, n.body)
        }
        if (seen != last) store.prefs.edit { putLong("seen", last) }
    }
}

class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val id = intent.data?.schemeSpecificPart ?: return
        if (Notices.show(context, Notices.REMINDERS, id.hashCode(), intent.getStringExtra("text").orEmpty(), "Recordatorio"))
            Store(context).prefs.edit { putLong("fired.$id", System.currentTimeMillis()) }
    }
}

/** Android borra las alarmas al reiniciar: se vuelven a poner. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action in setOf(Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_MY_PACKAGE_REPLACED, AlarmManager.ACTION_SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED))
            Reminders.arm(context, Store(context))
        if (intent.action != AlarmManager.ACTION_SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED) WakeService.askToResume(context)
    }
}

/** Cada 15 minutos (el mínimo de Android; puede retrasarse con el ahorro de batería). */
class SyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val store = Store(applicationContext)
        val s = store.session?.takeUnless { store.asleep } ?: return Result.success()
        Hands.checkLost(applicationContext)
        val client = BoothsClient(s.url, s.token)
        return try {
            Reminders.sync(applicationContext, store, client.agenda().reminders)
            Reminders.pullNotices(applicationContext, store, client) { title, body -> Notices.show(applicationContext, Notices.GENERAL, (title + body).hashCode(), title, body) }
            Result.success()
        } catch (_: ApiException) { Result.success() } // servidor apagado o fuera de casa: ya se probará en la próxima
    }
    companion object {
        private const val NAME = "sync"
        fun schedule(c: Context) = WorkManager.getInstance(c).enqueueUniquePeriodicWork(NAME, ExistingPeriodicWorkPolicy.KEEP,
            PeriodicWorkRequestBuilder<SyncWorker>(15, TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()).build())
        fun stop(c: Context) = WorkManager.getInstance(c).cancelUniqueWork(NAME)
    }
}
