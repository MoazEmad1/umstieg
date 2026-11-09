plugins {
    id("umstieg.java-conventions")
    alias(libs.plugins.spring.boot)
}

dependencies {
    implementation(platform(libs.spring.boot.dependencies))
    implementation("org.springframework.boot:spring-boot-starter")
    implementation("org.springframework.boot:spring-boot-starter-jackson")
    implementation(project(":feed-archive"))
    implementation(libs.gtfs.realtime.bindings)
    implementation(libs.commons.compress)
    implementation(libs.zstd.jni)

    testImplementation("org.springframework.boot:spring-boot-starter-test")
    testRuntimeOnly("org.junit.platform:junit-platform-launcher")
}
