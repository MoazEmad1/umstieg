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

include("rt-publisher")
project(":rt-publisher").projectDir = file("services/rt-publisher")

include("rt-sink")
project(":rt-sink").projectDir = file("services/rt-sink")

include("rider")
project(":rider").projectDir = file("services/rider")

include("feed-archive")
project(":feed-archive").projectDir = file("libs/feed-archive")

include("timetable")
project(":timetable").projectDir = file("libs/timetable")
