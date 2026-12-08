package com.aiinterviewer.mapper;

import org.apache.ibatis.annotations.Mapper;

import com.aiinterviewer.entity.InterviewSession;
import com.baomidou.mybatisplus.core.mapper.BaseMapper;

@Mapper
public interface InterviewSessionMapper extends BaseMapper<InterviewSession> {
}
