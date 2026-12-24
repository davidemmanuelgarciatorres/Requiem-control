pluginManagement {
    repositories {
        google { content { includeGroupByRegex("androidx.*"); includeGroupByRegex("com\\.android.*"); includeGroupByRegex("com\\.google.*") } }
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositories {
        google { content { includeGroupByRegex("androidx.*"); includeGroupByRegex("com\\.android.*"); includeGroupByRegex("com\\.google.*") } }
        mavenCentral()
    }
}
rootProject.name = "booths"

// shared se compila y se prueba sin el SDK de Android. La app necesita el SDK.
include(":shared")
if (System.getenv("ANDROID_HOME") != null || file("local.properties").exists()) include(":android", ":prueba")
