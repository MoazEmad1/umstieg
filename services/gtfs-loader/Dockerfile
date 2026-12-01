FROM eclipse-temurin:21.0.13_9-jdk-noble AS build
WORKDIR /src
COPY . .
RUN --mount=type=cache,target=/root/.gradle,sharing=locked ./gradlew :gtfs-loader:bootJar --no-daemon

FROM eclipse-temurin:21.0.13_9-jre-noble
RUN mkdir -p /data/gtfs/inbox && chown -R ubuntu:ubuntu /data/gtfs
USER ubuntu
WORKDIR /app
COPY --from=build /src/services/gtfs-loader/build/libs/gtfs-loader.jar app.jar
ENTRYPOINT ["java", "-XX:MaxRAMPercentage=75", "-jar", "app.jar"]
