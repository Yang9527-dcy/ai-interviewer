package com.aiinterviewer.config;

import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

import cn.dev33.satoken.interceptor.SaInterceptor;
import cn.dev33.satoken.stp.StpUtil;

/**
 * 鉴权拦截：{@code /api/**} 默认需登录。
 *
 * <p>排除项只有两类：
 * <ul>
 *   <li>登录接口本身；</li>
 *   <li>{@code /api/v1/test/**}——阶段一的自检端点，必须在没有账号时也可用。</li>
 * </ul>
 * 阶段二起新增业务接口时**不要**往排除表里加东西。
 */
@Configuration
public class SaTokenConfig implements WebMvcConfigurer {

    private static final String[] EXCLUDE_PATHS = {
            "/api/v1/auth/**",
            "/api/v1/test/**",
            "/actuator/**",
            "/v3/api-docs/**",
            "/swagger-ui/**",
            "/swagger-ui.html",
            "/error"
    };

    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        registry.addInterceptor(new SaInterceptor(handle -> StpUtil.checkLogin()))
                .addPathPatterns("/api/**")
                .excludePathPatterns(EXCLUDE_PATHS);
    }
}
