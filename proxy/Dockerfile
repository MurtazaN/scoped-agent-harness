# The scoping proxy image: a Maven-wrapper build stage, then a JRE 21 runtime.
#   docker build --build-arg PROXY_VERSION="0.2.0+$(git log -1 --format=%h -- proxy)" -t scoped-proxy proxy
FROM eclipse-temurin:21.0.13_9-jdk AS build
WORKDIR /src
COPY mvnw pom.xml ./
COPY .mvn .mvn
RUN sh mvnw -q -B dependency:go-offline
COPY src src
RUN sh mvnw -q -B -DskipTests package

FROM eclipse-temurin:21.0.13_9-jre
ARG PROXY_VERSION
RUN test -n "$PROXY_VERSION" || (echo "build arg PROXY_VERSION is required, as 0.2.0+<git log -1 --format=%h -- proxy>" >&2 && exit 1)
ENV PROXY_VERSION=$PROXY_VERSION \
    LOG_DIR=/app/logs/proxy
WORKDIR /app
COPY --from=build /src/target/scoped-proxy.jar /app/scoped-proxy.jar
EXPOSE 8081 8082
ENTRYPOINT ["java", "-jar", "/app/scoped-proxy.jar"]
