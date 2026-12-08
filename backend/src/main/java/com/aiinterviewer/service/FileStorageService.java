package com.aiinterviewer.service;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardOpenOption;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.HexFormat;
import java.util.Locale;
import java.util.Objects;
import java.util.Set;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;
import org.springframework.web.multipart.MultipartFile;

import com.aiinterviewer.common.ApiException;
import com.aiinterviewer.common.ErrorCode;

/**
 * 文件落地。
 *
 * <p>三条安全约束（设计书 §10.3）：
 * <ol>
 *   <li>只允许 PDF / DOCX，大小 ≤ 10MB；</li>
 *   <li>文件名只用于展示与取扩展名，**磁盘路径完全由内容哈希生成**，
 *       从根上消除路径穿越；</li>
 *   <li>写入前再次校验目标路径确实位于上传根目录之内。</li>
 * </ol>
 */
@Service
public class FileStorageService {

    private static final Logger log = LoggerFactory.getLogger(FileStorageService.class);

    private static final long MAX_SIZE = 10L * 1024 * 1024;
    private static final Set<String> ALLOWED_EXTENSIONS = Set.of("pdf", "docx");
    private static final DateTimeFormatter MONTH = DateTimeFormatter.ofPattern("yyyyMM");

    private final Path root;

    public FileStorageService(@Value("${app.upload-dir:uploads}") String uploadDir) {
        this.root = Paths.get(uploadDir).toAbsolutePath().normalize();
    }

    /**
     * 保存上传文件。
     *
     * @return 存储结果（含字节内容，避免调用方再从磁盘读一次）
     */
    public StoredFile store(MultipartFile file) {
        if (file == null || file.isEmpty()) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "上传文件为空");
        }
        if (file.getSize() > MAX_SIZE) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "文件超过 10MB 限制");
        }

        String originalName = StringUtils.cleanPath(Objects.requireNonNullElse(file.getOriginalFilename(), ""));
        if (originalName.contains("..")) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "文件名非法");
        }
        String extension = extensionOf(originalName);
        if (!ALLOWED_EXTENSIONS.contains(extension)) {
            throw new ApiException(ErrorCode.FILE_UNSUPPORTED,
                    "不支持的文件格式：" + (extension.isEmpty() ? "未知" : extension) + "，仅支持 PDF / DOCX");
        }

        byte[] content;
        try {
            content = file.getBytes();
        } catch (IOException exc) {
            throw new ApiException(ErrorCode.INTERNAL_ERROR, "读取上传文件失败：" + exc.getMessage());
        }

        String hash = sha256(content);
        String relativePath = LocalDate.now().format(MONTH) + "/" + hash + "." + extension;
        Path target = root.resolve(relativePath).normalize();
        if (!target.startsWith(root)) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "非法的存储路径");
        }

        try {
            Files.createDirectories(target.getParent());
            Files.write(target, content, StandardOpenOption.CREATE, StandardOpenOption.TRUNCATE_EXISTING);
        } catch (IOException exc) {
            throw new ApiException(ErrorCode.INTERNAL_ERROR, "文件写入失败：" + exc.getMessage());
        }

        log.info("已保存简历文件 name={} hash={} size={} path={}",
                originalName, hash.substring(0, 12), content.length, relativePath);
        return new StoredFile(originalName, relativePath, hash, content.length, extension, content);
    }

    public Path root() {
        return root;
    }

    private static String extensionOf(String name) {
        int dot = name.lastIndexOf('.');
        return dot < 0 ? "" : name.substring(dot + 1).toLowerCase(Locale.ROOT);
    }

    private static String sha256(byte[] content) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            return HexFormat.of().formatHex(digest.digest(content));
        } catch (NoSuchAlgorithmException exc) {
            throw new ApiException(ErrorCode.INTERNAL_ERROR, "SHA-256 不可用");
        }
    }

    /** 存储结果。 */
    public record StoredFile(
            String originalName,
            String relativePath,
            String hash,
            long size,
            String extension,
            byte[] content) {
    }
}
