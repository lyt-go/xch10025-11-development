"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from app.routers import education_flow, resource, cross_module

# 宣教发布交接路由必须放在通用资源路由之前注册，避免 /api/{module}/{entry_id} 抢先匹配。
# education_flow.router 挂 /api/education/*；threat_router 挂 /api/threat_assessment/{id}/* 别名。
ROUTERS = [
    education_flow.router,
    education_flow.threat_router,
    resource.router,
    cross_module.router,
]
