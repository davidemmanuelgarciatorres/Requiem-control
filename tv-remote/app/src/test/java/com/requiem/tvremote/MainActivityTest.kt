package com.requiem.tvremote

import android.view.KeyEvent
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.ViewModelProvider
import androidx.test.core.app.ActivityScenario
import com.requiem.tvremote.core.RemoteKey
import com.requiem.tvremote.core.TvKind
import com.requiem.tvremote.data.DeviceStore
import com.requiem.tvremote.data.TvDevice
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/** La app real, sin piezas simuladas, en la versión de Android más vieja, una intermedia y la más nueva. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [24, 29, 36])
class MainActivityTest {
    // Una sola prueba a propósito: AndroidX guarda la primera Application en un estático y, con varias, la
    // segunda leería los datos de la anterior.
    @Test
    fun `abre, va y viene de segundo plano, y los botones de volumen controlan la tele`() {
        ActivityScenario.launch(MainActivity::class.java).use { s ->
            s.onActivity {
                val vm = ViewModelProvider(it)[MainViewModel::class.java]
                assertEquals(Screen.ADD, vm.ui.value.screen)
                assertFalse("sin tele, el volumen es el del teléfono", vm.controlsVolume)
            }
            s.moveToState(Lifecycle.State.CREATED)
            s.moveToState(Lifecycle.State.RESUMED)
            s.recreate()
        }
        val codes = mapOf(RemoteKey.VOL_UP to "NEC:4:2", RemoteKey.POWER to "NEC:4:8")
        DeviceStore(RuntimeEnvironment.getApplication()).save(listOf(TvDevice(TvKind.INFRARED, "Tele", irCodes = codes)))
        ActivityScenario.launch(MainActivity::class.java).use { s ->
            s.onActivity {
                assertTrue(it.onKeyDown(KeyEvent.KEYCODE_VOLUME_UP, KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_VOLUME_UP)))
            }
        }
    }
}
