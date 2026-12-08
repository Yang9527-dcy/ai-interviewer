package com.aiinterviewer.config;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.crypto.password.PasswordEncoder;

import com.aiinterviewer.entity.SysUser;
import com.aiinterviewer.mapper.SysUserMapper;

/**
 * 首次启动时创建开发账号。
 *
 * <p>为什么不在 Flyway 里写死密码哈希：哈希与编码器实现绑定，写死以后改不了。
 * 这里在应用启动时用同一套 {@link PasswordEncoder} 生成，保证与登录校验一致。
 *
 * <p>仅在表为空时插入，幂等；生产环境请通过环境变量改掉默认口令。
 */
@Configuration
public class DefaultAdminInitializer {

    private static final Logger log = LoggerFactory.getLogger(DefaultAdminInitializer.class);

    static final String DEFAULT_USERNAME = "admin";
    static final String DEFAULT_PASSWORD = "admin123";

    @Bean
    public ApplicationRunner initDefaultAdmin(SysUserMapper userMapper, PasswordEncoder encoder) {
        return args -> {
            Long count = userMapper.selectCount(null);
            if (count != null && count > 0) {
                return;
            }
            SysUser admin = new SysUser();
            admin.setUsername(DEFAULT_USERNAME);
            admin.setPasswordHash(encoder.encode(DEFAULT_PASSWORD));
            admin.setDisplayName("演示管理员");
            admin.setRole(SysUser.ROLE_ADMIN);
            admin.setStatus(1);
            userMapper.insert(admin);
            log.warn("已创建默认开发账号 {} / {}（仅限本机演示，部署后请立即修改）",
                    DEFAULT_USERNAME, DEFAULT_PASSWORD);
        };
    }
}
