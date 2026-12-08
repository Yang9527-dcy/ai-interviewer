package com.aiinterviewer.mapper;

import org.apache.ibatis.annotations.Mapper;

import com.aiinterviewer.entity.JobTemplate;
import com.baomidou.mybatisplus.core.mapper.BaseMapper;

@Mapper
public interface JobTemplateMapper extends BaseMapper<JobTemplate> {
}