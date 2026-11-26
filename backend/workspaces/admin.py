from django.contrib import admin
from workspaces.models import (
    ActivityLog,
    Collection,
    Notification,
    UserAIModelConnection,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMembership,
)

admin.site.register(Workspace)
admin.site.register(WorkspaceMembership)
admin.site.register(WorkspaceInvitation)
admin.site.register(Collection)
admin.site.register(ActivityLog)
admin.site.register(Notification)
admin.site.register(UserAIModelConnection)
