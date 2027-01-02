plugins {
    id("umstieg.java-conventions")
    `java-library`
}

dependencies {
    api(platform(libs.spring.boot.dependencies))
    api("org.springframework:spring-jdbc")

    testImplementation(platform(libs.testcontainers.bom))
    testImplementation("org.junit.jupiter:junit-jupiter")
    testImplementation("org.assertj:assertj-core")
    testImplementation(libs.testcontainers.postgresql)
    testImplementation(libs.testcontainers.junit.jupiter)
    testRuntimeOnly("org.junit.platform:junit-platform-launcher")
    testRuntimeOnly("org.postgresql:postgresql")
    testRuntimeOnly("org.slf4j:slf4j-simple")
}

tasks.test {
    inputs.dir(rootProject.file("services/gtfs-loader/src/main/resources/db/migration"))
}
