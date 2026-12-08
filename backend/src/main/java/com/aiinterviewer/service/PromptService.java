package com.aiinterviewer.service;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import com.aiinterviewer.client.AiServiceClient;
import com.aiinterviewer.common.ApiException;
import com.aiinterviewer.common.ErrorCode;
import com.aiinterviewer.entity.PromptTemplateEntity;
import com.aiinterviewer.mapper.PromptTemplateEntityMapper;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;

/**
 * 提示词版本管理（FR-13）。
 *
 * <p>流程：库里存版本 → 激活某版本 → **推送**给模型服务缓存 → 运行时立即生效。
 * 关键是"推送"这一步：只改库不推送，模型服务仍在用内存里的旧模板，
 * 表现就是"我明明改了提示词却没效果"，很难排查。
 */
@Service
public class PromptService {

    private static final Logger log = LoggerFactory.getLogger(PromptService.class);

    private final PromptTemplateEntityMapper promptMapper;
    private final AiServiceClient aiServiceClient;

    public PromptService(PromptTemplateEntityMapper promptMapper, AiServiceClient aiServiceClient) {
        this.promptMapper = promptMapper;
        this.aiServiceClient = aiServiceClient;
    }

    public List<PromptView> list() {
        List<PromptTemplateEntity> rows = promptMapper.selectList(
                new LambdaQueryWrapper<PromptTemplateEntity>()
                        .orderByAsc(PromptTemplateEntity::getCode)
                        .orderByDesc(PromptTemplateEntity::getVersion));
        return rows.stream()
                .map(row -> new PromptView(
                        row.getId(), row.getCode(), row.getVersion(), row.getContent(),
                        row.getIsActive() != null && row.getIsActive() == 1,
                        row.getRemark(),
                        row.getContent() == null ? 0 : row.getContent().length()))
                .toList();
    }

    /** 新增（或覆盖同 code+version 的）版本。默认不激活，避免误改线上。 */
    public PromptView saveVersion(String code, String version, String content, String remark, boolean activate) {
        if (code == null || code.isBlank()) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "code 不能为空");
        }
        if (content == null || content.isBlank()) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "content 不能为空");
        }
        String effectiveVersion = (version == null || version.isBlank()) ? "v" + System.currentTimeMillis() : version.trim();

        PromptTemplateEntity existing = promptMapper.selectOne(
                new LambdaQueryWrapper<PromptTemplateEntity>()
                        .eq(PromptTemplateEntity::getCode, code.trim())
                        .eq(PromptTemplateEntity::getVersion, effectiveVersion)
                        .last("limit 1"));

        PromptTemplateEntity entity = existing == null ? new PromptTemplateEntity() : existing;
        entity.setCode(code.trim());
        entity.setVersion(effectiveVersion);
        entity.setContent(content);
        entity.setRemark(remark);
        entity.setIsActive(activate ? 1 : 0);
        if (existing == null) {
            promptMapper.insert(entity);
        } else {
            promptMapper.updateById(entity);
        }

        if (activate) {
            deactivateOthers(code.trim(), effectiveVersion);
            pushActivePrompts();
        }
        log.info("提示词已保存 code={} version={} active={}", code, effectiveVersion, activate);
        return new PromptView(entity.getId(), entity.getCode(), entity.getVersion(), entity.getContent(),
                activate, entity.getRemark(), content.length());
    }

    /** 激活指定版本并立即推送给模型服务。 */
    public int activate(String code, String version) {
        PromptTemplateEntity target = promptMapper.selectOne(
                new LambdaQueryWrapper<PromptTemplateEntity>()
                        .eq(PromptTemplateEntity::getCode, code)
                        .eq(PromptTemplateEntity::getVersion, version)
                        .last("limit 1"));
        if (target == null) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "提示词版本不存在：" + code + "@" + version);
        }
        deactivateOthers(code, version);
        promptMapper.update(null, new LambdaUpdateWrapper<PromptTemplateEntity>()
                .eq(PromptTemplateEntity::getId, target.getId())
                .set(PromptTemplateEntity::getIsActive, 1));
        return pushActivePrompts();
    }

    /** 把所有激活版本推给模型服务；返回生效条数。 */
    public int pushActivePrompts() {
        List<PromptTemplateEntity> actives = promptMapper.selectList(
                new LambdaQueryWrapper<PromptTemplateEntity>()
                        .eq(PromptTemplateEntity::getIsActive, 1));

        List<Map<String, Object>> payload = new ArrayList<>();
        for (PromptTemplateEntity entity : actives) {
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("code", entity.getCode());
            item.put("version", entity.getVersion());
            item.put("content", entity.getContent());
            payload.add(item);
        }

        try {
            aiServiceClient.reloadPrompts(Map.of("prompts", payload)).block();
            log.info("提示词已推送 {} 条：{}", payload.size(),
                    payload.stream().map(item -> item.get("code")).toList());
            return payload.size();
        } catch (RuntimeException exc) {
            // 推送失败不回滚库：库里仍是最新版本，重启或手动重推即可生效
            log.warn("提示词推送失败（库内已更新，可稍后重推）：{}", exc.getMessage());
            return 0;
        }
    }

    private void deactivateOthers(String code, String keepVersion) {
        promptMapper.update(null, new LambdaUpdateWrapper<PromptTemplateEntity>()
                .eq(PromptTemplateEntity::getCode, code)
                .ne(PromptTemplateEntity::getVersion, keepVersion)
                .set(PromptTemplateEntity::getIsActive, 0));
    }

    /** 提示词视图（含完整 content，供管理端编辑）。 */
    public record PromptView(
            Long id,
            String code,
            String version,
            String content,
            Boolean active,
            String remark,
            Integer chars) {
    }
}
