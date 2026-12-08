package com.aiinterviewer;

import org.mybatis.spring.annotation.MapperScan;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;

/**
 * 业务层入口。
 *
 * 启动时不做任何“外部依赖存在性”的硬性校验：数据库与 Redis 通过 Hikari / Lettuce
 * 的连接重试等待就绪，表结构由 Flyway 自动创建。任何一项缺失都会体现在
 * {@code /actuator/health} 上，而不是让进程直接崩溃。
 */
@SpringBootApplication
@ConfigurationPropertiesScan
@MapperScan("com.aiinterviewer.mapper")
public class AiInterviewerApplication {

    public static void main(String[] args) {
        SpringApplication.run(AiInterviewerApplication.class, args);
    }
}
