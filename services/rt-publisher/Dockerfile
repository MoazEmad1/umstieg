FROM eclipse-temurin:21.0.13_9-jdk-noble AS build
WORKDIR /src
COPY . .
RUN --mount=type=cache,target=/root/.gradle,sharing=locked ./gradlew :rt-publisher:bootJar --no-daemon

FROM eclipse-temurin:21.0.13_9-jre-noble
USER ubuntu
WORKDIR /app
COPY --from=build /src/services/rt-publisher/build/libs/rt-publisher.jar app.jar
ENTRYPOINT ["java", "-XX:MaxRAMPercentage=75", "-jar", "app.jar"]
