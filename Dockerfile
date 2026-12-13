# The whole harness in one image, for Amazon ECS or any Docker host: the mailbox, both proxies and the runner.
#   scripts/build_image.sh [tag]    sets the two version arguments from git and builds for linux/amd64 (ECS Fargate)
# The default command is scripts/run_pipeline.py; docker/entrypoint.sh starts the mailbox and proxies around it.

# The proxy jar, built as proxy/Dockerfile builds it. Java bytecode runs on any platform, so this stage runs on the
# build machine's own platform even when the image targets another.
FROM --platform=$BUILDPLATFORM eclipse-temurin:21.0.13_9-jdk AS proxy-build
WORKDIR /src
COPY proxy/mvnw proxy/pom.xml ./
COPY proxy/.mvn .mvn
RUN sed -i 's/\r$//' mvnw && sh mvnw -q -B dependency:go-offline
COPY proxy/src src
RUN sh mvnw -q -B -DskipTests package

FROM python:3.13.18-slim-trixie
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    JAVA_HOME=/opt/java/openjdk \
    PATH=/opt/java/openjdk/bin:$PATH
# curl tells the scripts that a server answers; tini, as PID 1, passes ECS's stop signal on to the entrypoint.
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl tini \
 && rm -rf /var/lib/apt/lists/*
# The Java 21 runtime proxy/Dockerfile uses, in the layout Adoptium documents for other base images.
COPY --from=eclipse-temurin:21.0.13_9-jre /opt/java/openjdk /opt/java/openjdk

WORKDIR /app
COPY requirements.txt .
RUN pip install --root-user-action=ignore -r requirements.txt
COPY --from=proxy-build /src/target/scoped-proxy.jar proxy/scoped-proxy.jar
COPY app/ app/
COPY evals/ evals/
COPY mailbox_server/ mailbox_server/
COPY data/ data/
COPY ollama/ ollama/
COPY scripts/ scripts/
COPY tests/ tests/
COPY docker/ docker/
COPY run_eval.py judge_eval.py score_eval.py pytest.ini ./
# A Windows checkout's line endings would break the shell scripts. The code stays read-only; the only folders a run
# writes belong to the unprivileged user, and any other user may write them too, for docker run --user $(id -u).
RUN sed -i 's/\r$//' docker/*.sh scripts/*.sh \
 && groupadd --gid 10001 harness \
 && useradd --create-home --uid 10001 --gid 10001 harness \
 && mkdir -p results logs evals/data/human_labels \
 && chown -R harness:harness results logs evals/data/human_labels \
 && chmod -R a+rwX results logs evals/data/human_labels

# The versions every run record carries. The image has no .git, so they come from the build; the entrypoint makes
# them win over any value passed in at run time.
ARG PROXY_VERSION
ARG HARNESS_COMMIT=unknown
RUN test -n "$PROXY_VERSION" \
 || (echo "build arg PROXY_VERSION is required; scripts/build_image.sh sets it from git" >&2 && exit 1)
ENV IMAGE_PROXY_VERSION=$PROXY_VERSION \
    IMAGE_HARNESS_COMMIT=$HARNESS_COMMIT \
    PROXY_JAR=/app/proxy/scoped-proxy.jar \
    PYTHON=python

USER harness
ENTRYPOINT ["/usr/bin/tini", "--", "bash", "/app/docker/entrypoint.sh"]
CMD ["python", "scripts/run_pipeline.py"]
