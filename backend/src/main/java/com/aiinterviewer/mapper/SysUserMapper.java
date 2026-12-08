package com.aiinterviewer.mapper;

import org.apache.ibatis.annotations.Mapper;

import com.aiinterviewer.entity.SysUser;
import com.baomidou.mybatisplus.core.mapper.BaseMapper;

@Mapper
public interface SysUserMapper extends BaseMapper<SysUser> {
}
