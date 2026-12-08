package com.aiinterviewer.mapper;

import org.apache.ibatis.annotations.Mapper;

import com.aiinterviewer.entity.QuestionEntity;
import com.baomidou.mybatisplus.core.mapper.BaseMapper;

@Mapper
public interface QuestionEntityMapper extends BaseMapper<QuestionEntity> {
}
