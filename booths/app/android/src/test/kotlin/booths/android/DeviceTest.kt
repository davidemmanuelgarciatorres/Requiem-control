package booths.android

import android.app.Activity
import android.app.AlarmManager
import android.app.Application
import android.app.NotificationManager
import android.content.Intent
import android.provider.AlarmClock
import android.provider.CalendarContract
import androidx.test.core.app.ApplicationProvider
import booths.Action
import booths.Reminder
import booths.boothsJson
import java.time.Instant
import java.time.ZoneId
import kotlin.test.BeforeTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNull
import kotlin.test.assertTrue
import kotlinx.serialization.json.jsonObject
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [36])
class DeviceTest {
    private val app: Application = ApplicationProvider.getApplicationContext()
    private val activity: Activity = Robolectric.buildActivity(Activity::class.java).setup().get()
    private fun run(tool: String, input: String) = kotlinx.coroutines.runBlocking { DeviceTools.run(activity, Action("a", "r", tool, "dispositivo", input = boothsJson.parseToJsonElement(input).jsonObject)) }
    private fun started(): Intent = shadowOf(activity).nextStartedActivity

    @BeforeTest fun keys() { FakeKeystore.install(); shadowOf(app).grantPermissions(android.Manifest.permission.POST_NOTIFICATIONS) }

    @Test fun `alarma y temporizador llevan los datos pedidos`() {
        run("device_alarm", """{"hour":7,"minute":5,"label":"Gimnasio"}""")
        started().run { assertEquals(AlarmClock.ACTION_SET_ALARM, action); assertEquals(7, getIntExtra(AlarmClock.EXTRA_HOUR, -1)); assertEquals(5, getIntExtra(AlarmClock.EXTRA_MINUTES, -1)); assertEquals("Gimnasio", getStringExtra(AlarmClock.EXTRA_MESSAGE)) }
        run("device_timer", """{"seconds":90}""")
        assertEquals(90, started().getIntExtra(AlarmClock.EXTRA_LENGTH, 0))
        assertFailsWith<DeviceError> { run("device_timer", "{}") }
    }

    @Test fun `el calendario se abre con la hora local`() {
        run("device_calendar", """{"title":"Dentista","start":"2027-01-05T10:00","end":"2027-01-05T11:00"}""")
        val i = started()
        assertEquals(Intent.ACTION_INSERT, i.action)
        assertEquals(3_600_000, i.getLongExtra(CalendarContract.EXTRA_EVENT_END_TIME, 0) - i.getLongExtra(CalendarContract.EXTRA_EVENT_BEGIN_TIME, 0))
        assertEquals("2027-01-05T16:00:00Z", Instant.ofEpochMilli(DeviceTools.millis("2027-01-05T10:00", ZoneId.of("America/Mexico_City"))).toString())
        assertFailsWith<DeviceError> { DeviceTools.millis("mañana") }
    }

    @Test fun `solo abre direcciones web`() {
        run("device_open_url", """{"url":"https://example.com"}"""); assertEquals("https://example.com", started().dataString)
        for (bad in listOf("intent://x#Intent;end", "file:///data/x", "javascript:alert(1)", "tel:123")) assertFailsWith<DeviceError>(bad) { run("device_open_url", """{"url":"$bad"}""") }
        assertNull(shadowOf(activity).nextStartedActivity)
        run("device_map", """{"query":"Zócalo & más","navigate":true}"""); assertEquals("google.navigation:q=Z%C3%B3calo%20%26%20m%C3%A1s", started().dataString)
    }

    @Test fun `si hay dudas entre apps pregunta`() {
        val apps = listOf("Calculadora", "Spotify", "Google Maps", "Google Fotos")
        assertEquals("Spotify", DeviceTools.pickApp("spotify", apps)); assertEquals("Google Fotos", DeviceTools.pickApp("fótos", apps))
        assertTrue("Google Fotos, Google Maps" in assertFailsWith<DeviceError> { DeviceTools.pickApp("google", apps) }.message!!)
        assertFailsWith<DeviceError> { DeviceTools.pickApp("Netflix", apps) }
    }

    @Test fun `los recordatorios suenan sin servidor y sobreviven a un reinicio`() {
        val store = Store(app)
        val alarms = shadowOf(app.getSystemService(AlarmManager::class.java))
        fun at(h: Long) = Instant.now().plusSeconds(h * 3600).toString()
        Reminders.sync(app, store, listOf(Reminder("a", "Pan", at(1)), Reminder("b", "Leche", at(2)), Reminder("c", "Pasado", at(-1))))
        assertEquals(2, alarms.scheduledAlarms.size)
        Reminders.sync(app, store, listOf(Reminder("a", "Pan integral", at(1))))
        assertEquals(1, alarms.scheduledAlarms.size)
        alarms.scheduledAlarms.toList().forEach { app.getSystemService(AlarmManager::class.java).cancel(it.operation!!) }
        BootReceiver().onReceive(app, Intent(Intent.ACTION_BOOT_COMPLETED))
        val pending = alarms.scheduledAlarms.single().operation!!
        ReminderReceiver().onReceive(app, shadowOf(pending).savedIntent)
        val shown = shadowOf(app.getSystemService(NotificationManager::class.java)).allNotifications.single()
        assertEquals("Pan integral", shown.extras.getString("android.title"))
    }

    @Test fun `el token se guarda cifrado y se olvida del todo`() {
        val store = Store(app)
        store.session = Session("https://casa", "id", "Tel", "secreto-123")
        assertTrue(store.prefs.all.values.none { "secreto-123" in it.toString() })
        assertEquals("secreto-123", Store(app).session!!.token)
        FakeKeystore.lose(); assertNull(Store(app).session)
        store.session = null; assertNull(store.prefs.getString("token", null))
    }

    @Test fun `markdown sencillo`() {
        val t = markdown("## Plan\n- **Uno** y `dos`")
        assertEquals("Plan\n•  Uno y dos", t.text); assertEquals(3, t.spanStyles.size)
    }
}
