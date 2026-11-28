"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import reconcile, resource, cross_module

# 固定前缀 /api/reconcile、/api/cross 必须先于 /api/{module} 注册。
ROUTERS = [reconcile, cross_module, resource]
