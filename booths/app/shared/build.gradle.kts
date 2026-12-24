import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    alias(libs.plugins.kotlin.multiplatform)
    alias(libs.plugins.kotlin.serialization)
}

kotlin {
    // Una sola JVM sirve para Android y para un cliente de escritorio. iOS añadiría aquí sus destinos
    // y su propia versión de BoothsClient; todo lo de commonMain se reutiliza tal cual.
    jvm { compilerOptions { jvmTarget = JvmTarget.JVM_17 } }
    sourceSets {
        commonMain.dependencies {
            api(libs.coroutines)
            api(libs.serialization)
        }
        jvmMain.dependencies { implementation(libs.okhttp) } // solo para las pláticas: WebSocket
        jvmTest.dependencies { implementation(kotlin("test-junit5")) }
    }
}

tasks.withType<Test> {
    useJUnitPlatform()
    testLogging { events("failed", "skipped"); exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL }
}
