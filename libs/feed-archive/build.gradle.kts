plugins {
    id("umstieg.java-conventions")
    `java-library`
}

dependencies {
    api(platform(libs.spring.boot.dependencies))
    api(libs.gtfs.realtime.bindings)
    api("tools.jackson.core:jackson-databind")
    implementation(libs.commons.compress)
    implementation(libs.zstd.jni)
}
