package com.requiem.tvremote

import android.graphics.Color
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Bundle
import android.view.KeyEvent
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import com.requiem.tvremote.ui.App
import com.requiem.tvremote.ui.AppTheme

class MainActivity : ComponentActivity() {
    private val vm: MainViewModel by viewModels()
    private val connectivity by lazy { getSystemService(ConnectivityManager::class.java) }

    /**
     * Si el Wi‑Fi no tiene internet, Android manda todo por datos móviles y la tele queda inalcanzable.
     * Esto amarra la app al Wi‑Fi mientras está abierta.
     */
    private val wifi = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) {
            val rerouted = connectivity.activeNetwork != network
            connectivity.bindProcessToNetwork(network)
            runOnUiThread { vm.onWifi(rerouted) }
        }

        override fun onLost(network: Network) {
            if (connectivity.boundNetworkForProcess == network) connectivity.bindProcessToNetwork(null)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(SystemBarStyle.dark(Color.TRANSPARENT), SystemBarStyle.dark(Color.TRANSPARENT))
        setContent { AppTheme { App(vm) } }
    }

    override fun onStart() {
        super.onStart()
        val request = NetworkRequest.Builder()
            .addTransportType(NetworkCapabilities.TRANSPORT_WIFI)
            .removeCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
            .build()
        connectivity.registerNetworkCallback(request, wifi)
        vm.onForeground()
    }

    override fun onStop() {
        super.onStop()
        vm.onBackground()
        connectivity.unregisterNetworkCallback(wifi)
        connectivity.bindProcessToNetwork(null)
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        val handled = when (keyCode) {
            KeyEvent.KEYCODE_VOLUME_UP -> vm.volumeButton(up = true)
            KeyEvent.KEYCODE_VOLUME_DOWN -> vm.volumeButton(up = false)
            else -> false
        }
        return handled || super.onKeyDown(keyCode, event)
    }

    override fun onKeyUp(keyCode: Int, event: KeyEvent?): Boolean {
        // Sin esto algunos teléfonos muestran su propia barra de volumen al soltar.
        val volume = keyCode == KeyEvent.KEYCODE_VOLUME_UP || keyCode == KeyEvent.KEYCODE_VOLUME_DOWN
        return (volume && vm.controlsVolume) || super.onKeyUp(keyCode, event)
    }
}
