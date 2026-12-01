FROM eclipse-temurin:21.0.13_9-jdk-noble AS build
WORKDIR /src
COPY . .
RUN --mount=type=cache,target=/root/.gradle,sharing=locked ./gradlew :rt-sink:bootJar --no-daemon

FROM eclipse-temurin:21.0.13_9-jre-noble
USER ubuntu
WORKDIR /app
COPY --from=build /src/services/rt-sink/build/libs/rt-sink.jar app.jar
ENTRYPOINT ["java", "-XX:MaxRAMPercentage=75", "-jar", "app.jar"]
