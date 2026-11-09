pluginManagement {
    repositories {
        mavenCentral()
        gradlePluginPortal()
    }
}

rootProject.name = "umstieg"

dependencyResolutionManagement {
    repositories {
        mavenCentral()
    }
}

include("collector")
project(":collector").projectDir = file("services/collector")

include("gtfs-loader")
project(":gtfs-loader").projectDir = file("services/gtfs-loader")

include("feed-archive")
project(":feed-archive").projectDir = file("libs/feed-archive")
