'''
后端国际化：按请求语言返回报错 / 成功提示（默认英文）。
Backend i18n: return error/success messages in the request language (English by default).

实现方式 / How it works:
    - 以中文原文为 msgid 建立到英文的映射表（gettext 风格的懒翻译），
      这样 views/auth/admin 里的 handler 不用改动，只在出口集中翻译。
      Chinese source strings act as msgids, so route handlers need no changes.
    - 带参数的提示（如「不支持的文件格式: .zip」）用正则规则匹配。
      Messages with parameters are matched by regex rules.
    - 通过自定义 JSON Provider 在 jsonify 序列化时翻译 error / message 字段，
      避免直接改写 Response body 带来的 Content-Length 问题。
      A custom JSON provider translates on serialisation, which avoids the
      Content-Length pitfalls of rewriting the response body.
    - 语言来自前端写入的 cookie（ops-wiki-lang），默认 en。
      Language comes from the cookie set by the front end; defaults to English.

注意：新增中文提示后，请同步在 EN / PATTERNS 中补充，否则英文界面下会残留中文；
scripts/check_i18n.py 会做这个一致性检查。
NOTE: add new Chinese messages to EN / PATTERNS as well, otherwise they stay
Chinese in the English UI. scripts/check_i18n.py verifies this.
'''
from __future__ import annotations

import re

from flask import request
from flask.json.provider import DefaultJSONProvider

COOKIE_NAME = 'ops-wiki-lang'
DEFAULT_LANG = 'en'


# 当前请求语言（无请求上下文或缺省时用默认语言）
# Current request language, defaulting when there is no request context
def lang() -> str:
    try:
        value = request.cookies.get(COOKIE_NAME)
    except RuntimeError:
        value = None
    return 'zh' if value == 'zh' else DEFAULT_LANG


# 中文原文 -> 英文（精确匹配）
# Chinese source string -> English (exact match)
EN = {
    # 通用校验 / General validation
    '标题不能为空': 'Title is required',
    '父节点不存在': 'Parent node not found',
    '同级已存在相同标题': 'A node with the same title already exists at this level',
    '类型无效，必须为 document 或 article': 'Invalid type; must be document or article',
    '根节点必须为文档类型': 'Root nodes must be of type document',
    '启用锁定必须设置密码': 'A password is required to enable the lock',
    '只有文章支持密码锁定': 'Only articles support password locking',
    '此文章未锁定': 'This article is not locked',
    '密码错误': 'Incorrect password',
    # 权限 / Permissions
    '无权访问此节点': 'You are not allowed to access this node',
    '无权操作此节点': 'You are not allowed to modify this node',
    '无权删除此节点': 'You are not allowed to delete this node',
    # API Key / API 密钥
    'API 密钥仅有只读权限': 'API keys are read-only',
    '该文档已开启文档保护，API 无法读取': 'This document is protected and cannot be read via the API',
    '锁定文章无法通过 API 读取': 'Locked articles cannot be read via the API',
    'api_hidden 必须为布尔值': 'api_hidden must be a boolean',
    '阅读位置无效': 'Invalid reading position',
    '文档保护已开启，API 将无法读取': 'Document protection enabled; the API can no longer read it',
    '文档保护已关闭，API 恢复读取': 'Document protection disabled; the API can read it again',
    '受文档保护的节点不能分享或授权': 'Protected documents cannot be shared or granted',
    '受文档保护的节点不能转让': 'Protected documents cannot be transferred',
    'API 密钥无法读取图片': 'API keys cannot read images',
    '只有所有者才能编辑此节点': 'Only the owner can edit this node',
    '只有所有者才能分享此节点': 'Only the owner can share this node',
    '只有所有者才能取消分享': 'Only the owner can cancel sharing',
    '只有所有者才能转让': 'Only the owner can transfer ownership',
    '只读': 'Read-only',
    # 移动 / Moving nodes
    '不能移动到自身': 'Cannot move a node into itself',
    '不能移动到子节点下': 'Cannot move a node under its own descendant',
    '请选择要移动的节点': 'Please select nodes to move',
    '一次最多移动 500 个节点': 'At most 500 nodes can be moved at once',
    '节点参数无效': 'Invalid node parameters',
    '部分节点不存在': 'Some nodes do not exist',
    '目标节点下已存在同名节点': 'A node with the same title already exists under the target',
    '移动节点失败': 'Failed to move node(s)',
    # 分享 / 权限管理 / Sharing and permission management
    '用户不存在或未激活': 'User not found or inactive',
    '该用户已有访问权限': 'This user already has access',
    '该用户没有访问权限': 'This user has no access',
    '该用户暂未生成加密密钥': "This user hasn't generated an encryption key yet",
    '部分用户不存在': 'Some users do not exist',
    '节点和用户不能为空': 'Nodes and users are required',
    '已取消分享': 'Sharing cancelled',
    # 转让 / Ownership transfer
    '目标用户不存在或未激活': 'Target user not found or inactive',
    '解密内容失败，无法转让': 'Failed to decrypt content; cannot transfer',
    # 导入 / Import
    '没有可导入的数据': 'No data to import',
    '目标节点不存在': 'Target node not found',
    '只能导入到自己的节点下': 'You can only import into your own nodes',
    '只能在自己的节点下创建': 'You can only create nodes under your own nodes',
    '只能移动到自己的节点下': 'You can only move nodes under your own nodes',
    '存在不属于你的子节点，无法删除': 'Cannot delete: some descendants are not owned by you',
    '一次最多导入 500 个节点': 'At most 500 nodes can be imported at once',
    '请选择文件': 'Please choose a file',
    '仅支持 .doc/.docx 格式': 'Only .doc/.docx format is supported',
    '仅支持 .xlsx/.xls 格式': 'Only .xlsx/.xls format is supported',
    '服务器未安装 python-docx': 'python-docx is not installed on the server',
    '服务器未安装 openpyxl': 'openpyxl is not installed on the server',
    '导入 .doc 需要安装 LibreOffice': 'Importing .doc requires LibreOffice',
    'Word 文档转换失败': 'Failed to convert the Word document',
    '无法解析该 Word 文档': 'Unable to parse the Word document',
    '无法解析该 Excel 文件': 'Unable to parse the Excel file',
    '导入文档': 'Imported document',
    # 图片 / Images
    '请选择图片文件': 'Please choose an image file',
    '读取图片失败': 'Failed to read the image',
    '保存图片失败': 'Failed to save the image',
    '图片超过 20MB': 'Image exceeds 20 MB',
    '图片内容无效': 'Invalid image content',
    '外链图片转换任务已开始': 'Remote image conversion started',
    '已有转换任务在进行中': 'A conversion task is already running',
    # 认证 / Authentication
    '注册已关闭': 'Registration is closed',
    '初始化令牌错误': 'Invalid setup token',
    '尝试过于频繁，请稍后再试': 'Too many attempts; please try again later',
    '请求来源不合法': 'Invalid request origin',
    '文件过大': 'File is too large',
    '邮箱不能为空': 'Email is required',
    '邮箱格式不正确': 'Invalid email format',
    '密码至少6位': 'Password must be at least 6 characters',
    '该邮箱已被注册': 'This email is already registered',
    '邮箱或密码错误': 'Incorrect email or password',
    '账号或密码错误': 'Incorrect account or password',
    '账户待审批，请联系管理员': 'Your account is pending approval; please contact an administrator',
    '注册成功': 'Registered successfully',
    '已登出': 'Logged out',
    '未登录': 'Not logged in',
    '不能停用自己的账户': 'You cannot deactivate your own account',
    '用户已激活': 'User activated',
    '用户已停用': 'User deactivated',
    # 账号自助 / 改密 / API Key（账号管理闭环）
    # Account self-service: password change and API keys
    '当前密码不正确': 'Current password is incorrect',
    '新密码不能与初始密码相同': 'The new password cannot be the default password',
    '新密码不能与当前密码相同': 'The new password must differ from the current one',
    '新密码不能与账号或邮箱相同': 'The new password cannot match your account or email',
    '密码已更新': 'Password updated',
    '昵称过长': 'Nickname is too long',
    '已保存': 'Changes saved',
    '管理员账号不提供 API Key': 'API keys are not available for the administrator account',
    # 用户管理 / User management
    '用户已创建': 'User created',
    '邮箱绑定后不能解绑': 'A bound email cannot be unbound',
    '不能重置自己的密码': 'You cannot reset your own password',
    '密码已重置': 'Password reset',
    '请先修改初始密码': 'Change the initial password first',
    '不能取消自己的管理员权限': 'You cannot revoke your own admin role',
    '该账号未绑定邮箱，取消管理员后将无法登录':
        'This account has no email bound; revoking its admin role would lock it out',
    # 语义检索 / Semantic search
    '语义检索不可用：缺少 embedding 依赖或模型文件': 'Semantic search unavailable: missing embedding dependencies or model files',
    '语义检索初始化失败，请查看服务日志': 'Semantic search failed to initialize; check the service logs',
    '语义检索查询失败': 'Semantic search query failed',
    # AI 供应商与润色 / 校验 / 选中润色 / AI provider and polish / verify / selection
    'AI 服务未配置，请先在账号菜单中配置 AI 供应商':
        'AI provider is not configured. Please set it up in the account menu first',
    'AI URL 不能为空': 'AI URL is required',
    'AI 地址不合法': 'Invalid AI URL',
    'AI 地址不能指向内网或本机地址':
        'AI URL cannot point to a private or local address',
    '请填写模型名称': 'Model name is required',
    '模型名称过长': 'Model name is too long',
    'max_tokens 必须为正整数': 'max_tokens must be a positive integer',
    'max_tokens 超出允许范围': 'max_tokens is out of range',
    'API Key 过长': 'API key is too long',
    '请填写 API Key': 'API key is required',
    '当前账号缺少加密密钥，无法保存 AI 配置':
        'This account has no encryption key; AI configuration cannot be saved',
    'AI 配置无效': 'Invalid AI configuration',
    'AI 配置已保存': 'AI configuration saved',
    'AI 配置解密失败，请重新保存 AI 配置':
        'Failed to decrypt AI configuration; please save it again',
    '服务器未安装 openai SDK': 'The openai SDK is not installed on the server',
    'AI 服务请求失败': 'AI service request failed',
    'AI 服务返回内容为空': 'AI service returned empty content',
    'AI 服务返回格式无效': 'AI service returned invalid format',
    '文章分段无效': 'Invalid article blocks',
    '文章分段过多': 'Too many article blocks',
    '文章内容过长': 'Article content is too long',
    '文章内容超出上下文窗口': 'Article content exceeds the model context window',
    '文章内容为空': 'Article content is empty',
    'AI 未能生成检索关键词': 'AI could not generate search queries',
    '联网搜索失败，请稍后重试': 'Web search failed; please try again later',
    '联网搜索未返回结果': 'Web search returned no results',
    '选中文本不能为空': 'Selected text is empty',
    '选中文本过长': 'Selected text is too long',
    '节点不存在': 'Node not found',
    '请求格式无效': 'Invalid request format',
    'API 密钥无法使用 AI 功能': 'API keys cannot use AI features',
    '只有所有者才能使用 AI 功能': 'Only the owner can use AI features',
    '锁定文章无法使用 AI 功能': 'Locked articles cannot use AI features',
}


# 带参数的中文提示 -> 英文模板（顺序敏感：更具体的放前面）
# Parameterised messages: regex to English template (specific rules first)
PATTERNS = [
    (re.compile(r'密码至少(\d+)位'),
     lambda m: f'Password must be at least {m.group(1)} characters'),
    (re.compile(r'不支持的文件格式: (.+)，请使用 Markdown 导入'),
     lambda m: f'Unsupported file format: {m.group(1)}; please use Markdown import'),
    (re.compile(r'不支持的文件格式: (.+)'),
     lambda m: f'Unsupported file format: {m.group(1)}'),
    (re.compile(r'不支持的图片格式: (.+)'),
     lambda m: f'Unsupported image format: {m.group(1)}'),
    (re.compile(r'节点已删除，(\d+) 个子节点已上移'),
     lambda m: f'Node deleted; {m.group(1)} child node(s) moved up'),
    (re.compile(r'已将「(.+?)」分享给 (.+?)！'),
     lambda m: f'Shared “{m.group(1)}” with {m.group(2)}!'),
    (re.compile(r'成功导入 (\d+) 个节点'),
     lambda m: f'Successfully imported {m.group(1)} node(s)'),
    (re.compile(r'已授权 (\d+) 条'),
     lambda m: f'{m.group(1)} granted'),
    (re.compile(r'已撤销 (\d+) 条'),
     lambda m: f'{m.group(1)} revoked'),
    (re.compile(r'已移动 (\d+) 个节点'),
     lambda m: f'Moved {m.group(1)} node(s)'),
    (re.compile(r'已转让 (\d+) 个节点给 (.+)'),
     lambda m: f'Transferred {m.group(1)} node(s) to {m.group(2)}'),
    (re.compile(r'无权操作节点 (\d+)'),
     lambda m: f'Not allowed to modify node {m.group(1)}'),
]


# 需要按语言生成的消息（邮件等，因为不是 JSON 响应，走 t()）
# Per-language templates for non-JSON messages such as emails
MESSAGES = {
    'email.share.subject': {
        'en': '{nickname} shared the document “{title}” with you',
        'zh': '{nickname} 分享了文档《{title}》给你',
    },
    'email.share.body': {
        'en': '{nickname} shared the document “{title}” with you. Please log in to view it.',
        'zh': '用户 {nickname} 将文档《{title}》分享给了你，请登录查看。',
    },
}


# 把一段中文提示翻成当前语言（已经是对应语言则原样返回）
# Translate a message into the current language; returns it unchanged if already English
def translate(text: str) -> str:
    if not text:
        return text

    direct = EN.get(text)
    if direct is not None:
        return direct

    # 注册校验错误是 '; ' 拼接的多条，逐段翻译
    # Registration validation errors are joined with '; ', so translate each part
    if '; ' in text:
        return '; '.join(translate(part) for part in text.split('; '))

    for pattern, render in PATTERNS:
        match = pattern.fullmatch(text)
        if match:
            return render(match)

    return text


# 按 key + 参数取当前语言的文案（邮件等非 JSON 场景）
# Look up a message by key with parameters (emails and other non-JSON cases)
def t(key: str, **params) -> str:
    entry = MESSAGES.get(key)
    if not entry:
        return key
    text = entry.get(lang()) or entry.get(DEFAULT_LANG, key)
    for name, value in params.items():
        text = text.replace('{' + name + '}', str(value))
    return text


# 递归翻译 dict / list 里的 error / message 字段
# Recursively translate error/message fields inside dicts and lists
def _translate_fields(obj):
    if isinstance(obj, dict):
        result = {}
        for key, value in obj.items():
            if key in ('error', 'message') and isinstance(value, str):
                result[key] = translate(value)
            else:
                result[key] = _translate_fields(value)
        return result
    if isinstance(obj, list):
        return [_translate_fields(item) for item in obj]
    return obj


# 自定义 JSON 序列化：英文请求下自动翻译提示文案
# Custom JSON serialisation: translate messages when the request is English
class I18nJSONProvider(DefaultJSONProvider):
    def dumps(self, obj, **kwargs):
        if lang() == DEFAULT_LANG:
            obj = _translate_fields(obj)
        kwargs.setdefault('ensure_ascii', False)
        return super().dumps(obj, **kwargs)
