// App de mentira para probar BOOTHS en un emulador: un reproductor que admite Android Auto y una pantalla con lista y botón de enviar.
plugins { alias(libs.plugins.android.application) }

android {
    namespace = "org.ejemplo.musica"
    compileSdk { version = release(37) { minorApiLevel = 1 } }
    defaultConfig { applicationId = "org.ejemplo.musica"; minSdk = 26; targetSdk = 36; versionCode = 1; versionName = "1" }
}
