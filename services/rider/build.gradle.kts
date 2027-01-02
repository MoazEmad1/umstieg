plugins {
    id("umstieg.java-conventions")
    alias(libs.plugins.spring.boot)
}

dependencies {
    implementation(platform(libs.spring.boot.dependencies))
    implementation(project(":timetable"))
    implementation("org.springframework.boot:spring-boot-starter-webmvc")
    implementation("org.springframework.boot:spring-boot-starter-jdbc")
    implementation("org.postgresql:postgresql")

    testImplementation(platform(libs.testcontainers.bom))
    testImplementation("org.springframework.boot:spring-boot-starter-test")
    testImplementation(libs.testcontainers.postgresql)
    testImplementation(libs.testcontainers.junit.jupiter)
    testRuntimeOnly("org.junit.platform:junit-platform-launcher")
}

tasks.test {
    inputs.dir(rootProject.file("services/gtfs-loader/src/main/resources/db/migration"))
    inputs.dir(rootProject.file("services/rt-sink/src/main/resources/db/migration"))
    inputs.file(rootProject.file("deploy/rider-role.sql"))
}
