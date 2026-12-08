# 多阶段构建：maven 构建层 + JRE 运行层。
# 宿主机不装 JDK 也能起来；交付时同一镜像可直接用于 compose。
FROM maven:3.9-eclipse-temurin-17 AS builder

WORKDIR /build
# 先只拷 pom，把依赖层缓存下来（改代码不会重装依赖）
COPY pom.xml ./
RUN mvn -B -q dependency:go-offline

COPY src ./src
RUN mvn -B -q clean package -DskipTests

FROM eclipse-temurin:17-jre

ENV TZ=Asia/Shanghai \
    JAVA_OPTS="-XX:MaxRAMPercentage=75 -Duser.timezone=Asia/Shanghai"

WORKDIR /app

# healthcheck 需要 curl；运行时镜像默认没有，装最小集合
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl tzdata \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /build/target/app.jar /app/app.jar

EXPOSE 8080

HEALTHCHECK --interval=10s --timeout=3s --start-period=45s --retries=8 \
    CMD curl -fsS http://127.0.0.1:8080/actuator/health || exit 1

ENTRYPOINT ["sh", "-c", "exec java $JAVA_OPTS -jar /app/app.jar"]
