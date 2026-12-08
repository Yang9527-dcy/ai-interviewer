package com.aiinterviewer.config;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.stereotype.Component;

import com.aiinterviewer.service.PromptService;

/**
 * 启动时把库里的激活提示词同步给模型服务。
 *
 * <p>为什么需要：模型服务的内存缓存是空的，如果只靠"管理端点激活"才推送，
 * 那么重启后端之后、第一次打开管理端之前，模型服务用的是内置默认模板——
 * 表现就是"我明明激活过，怎么又回默认了"。
 *
 * <p>失败只告警不阻断：模型服务没起来时后端仍应能启动（它有自己的降级）。
 */
@Component
public class PromptStartupSync implements ApplicationRunner {

    private static final Logger log = LoggerFactory.getLogger(PromptStartupSync.class);

    private final PromptService promptService;

    public PromptStartupSync(PromptService promptService) {
        this.promptService = promptService;
    }

    @Override
    public void run(ApplicationArguments args) {
        try {
            int applied = promptService.pushActivePrompts();
            if (applied > 0) {
                log.info("启动同步：{} 条激活提示词已推送到模型服务", applied);
            } else {
                log.warn("启动同步：没有推送任何提示词（库为空或模型服务不可用），将使用模型服务内置默认模板");
            }
        } catch (Exception exc) {
            log.warn("启动同步提示词失败（不影响服务启动）：{}", exc.getMessage());
        }
    }
}
