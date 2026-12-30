'''
数据库模型：User（账号）、Node（文档树节点）、NodePermission（授权记录）。
Database models: User, Node (tree node) and NodePermission (grant record).
'''
from datetime import datetime

from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import UserMixin

from ..core.extensions import db


# 用户账号：邮箱登录、密码哈希、RSA 密钥对（用于内容加密）
# User account: email login, password hash and an RSA key pair for content encryption
class User(db.Model, UserMixin):

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    nickname = db.Column(db.String(80))
    is_active = db.Column(db.Boolean, default=False)
    is_admin = db.Column(db.Boolean, default=False)
    # 密码仍是初始密码（引导 admin / 管理员新建用户 / 重置密码）时为 True，
    # 登录后必须先完成修改才能使用系统
    # True while the password is still the initial one (bootstrapped admin, users
    # created by an admin, or after a reset); a change is forced after login
    must_change_password = db.Column(db.Boolean, default=False)
    # 最近一次成功登录时间；引导 admin 在首次登录前为 None
    # Last successful login; None until the bootstrapped admin logs in for the first time
    last_login_at = db.Column(db.DateTime, nullable=True)
    rsa_public_key = db.Column(db.Text, default='')
    rsa_private_key = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # 设置密码（werkzeug 哈希，不存明文）
    # Hash and store the password (never keep the plaintext)
    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    # 校验密码
    # Verify a candidate password
    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def __repr__(self) -> str:
        return f'<User {self.email}>'


# wiki 页面树节点，支持无限层级；document 为目录，article 为文章
# A wiki tree node with unlimited nesting: "document" folders and "article" pages
class Node(db.Model):

    id = db.Column(db.Integer, primary_key=True)
    parent_id = db.Column(
        db.Integer,
        db.ForeignKey('node.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, default='')
    type = db.Column(db.String(20), default='document')
    owner_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True, index=True)
    # AES 密钥用所有者 RSA 公钥加密后存这里（base64）；None 表示旧数据或未加密内容
    # AES key wrapped with the owner's RSA public key (base64); None means plaintext
    encrypted_key = db.Column(db.Text, nullable=True)
    # 是否启用密码锁定 / whether the password lock is enabled
    is_locked = db.Column(db.Boolean, default=False, nullable=False)
    # 锁定密码哈希（werkzeug pbkdf2），未锁定为 None
    # Hash of the lock passphrase (werkzeug pbkdf2); None when not locked
    lock_password_hash = db.Column(db.Text, nullable=True)
    # 文档保护：开启后 API（只读对接）无法读取该节点及其整棵子树；Web 端不受影响
    # Document protection: when on, the API cannot read this node or its subtree; the web UI is unaffected
    api_hidden = db.Column(db.Boolean, default=False, nullable=False)
    sort_order = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    children = db.relationship(
        'Node', backref=db.backref('parent', remote_side=[id]), lazy='dynamic'
    )

    owner = db.relationship('User', foreign_keys=[owner_id])

    __table_args__ = (
        # 同一父节点下标题唯一
        # Titles must be unique among siblings
        db.UniqueConstraint('parent_id', 'title', name='uq_parent_title'),
    )

    def __repr__(self) -> str:
        return f'<Node {self.title}>'


# 每用户每篇文章的阅读位置（编辑区滚动高度）；换文章后恢复到上次停下的位置
# Per-user, per-article reading position (editor scroll offset); restored on reopen
class ReadingPosition(db.Model):

    __tablename__ = 'reading_position'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True
    )
    node_id = db.Column(
        db.Integer, db.ForeignKey('node.id', ondelete='CASCADE'), nullable=False, index=True
    )
    scroll_top = db.Column(db.Integer, nullable=False, default=0)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    __table_args__ = (
        db.UniqueConstraint('user_id', 'node_id', name='uq_reading_position_user_node'),
    )

    def __repr__(self) -> str:
        return f'<ReadingPosition user={self.user_id} node={self.node_id} top={self.scroll_top}>'


# 节点授权/回收记录：is_active=True 表示授权有效，False 表示已回收
# Node grant record: is_active=True means granted, False means revoked
class NodePermission(db.Model):

    __tablename__ = 'node_permission'

    id = db.Column(db.Integer, primary_key=True)
    node_id = db.Column(db.Integer, db.ForeignKey('node.id', ondelete='CASCADE'), nullable=False, index=True)
    grantor_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    grantee_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('node_id', 'grantee_id', name='uq_node_grantee'),
        db.Index('ix_node_permission_node_grantee', 'node_id', 'grantee_id'),
    )

    def __repr__(self) -> str:
        return f'<NodePermission node={self.node_id} grantee={self.grantee_id} active={self.is_active}>'


# 机器对接用的只读 API Key：明文只在创建时返回一次，库中只存 sha256 哈希
# Read-only API key for machine access; plaintext is shown once, only its sha256 hash is stored
class ApiKey(db.Model):

    __tablename__ = 'api_key'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True
    )
    # 用途备注，如 ai-coach / family-companion
    # Purpose note, e.g. ai-coach / family-companion
    name = db.Column(db.String(80), nullable=False, default='default')
    # sha256(明文) 的十六进制串，全局唯一
    # Hex digest of sha256(plaintext); globally unique
    key_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)
    # 明文前缀，便于在列表中辨认（不足以还原明文）
    # Plaintext prefix for identification (not enough to recover the key)
    key_prefix = db.Column(db.String(16), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_used_at = db.Column(db.DateTime, nullable=True)
    # 可选过期时间；None 表示长期有效（仍受吊销控制）
    # Optional expiry; None means valid until revoked
    expires_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship('User', backref=db.backref('api_keys', lazy='dynamic'))

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'user_id': self.user_id,
            'name': self.name,
            'key_prefix': self.key_prefix,
            'is_active': bool(self.is_active),
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'last_used_at': self.last_used_at.isoformat() if self.last_used_at else None,
            'expires_at': self.expires_at.isoformat() if self.expires_at else None,
        }

    def __repr__(self) -> str:
        return f'<ApiKey {self.key_prefix}… user={self.user_id}>'


# 每个用户（租户）的 AI 供应商配置：URL / 加密 API Key / 模型 / 最大输出 token
# Per-user (tenant) AI provider configuration: URL, encrypted API key, model and max tokens
class AiProviderConfig(db.Model):

    __tablename__ = 'ai_provider_config'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey('user.id', ondelete='CASCADE'),
        nullable=False,
        unique=True,
        index=True,
    )
    url = db.Column(db.String(500), nullable=False, default='')
    # API Key 用用户 RSA 公钥混合加密：密文 + 被包裹的 AES 密钥
    # API key encrypted with the user's RSA public key: ciphertext + wrapped AES key
    api_key_ciphertext = db.Column(db.Text, nullable=False, default='')
    api_key_wrapped = db.Column(db.Text, nullable=False, default='')
    model = db.Column(db.String(200), nullable=False, default='')
    max_tokens = db.Column(db.Integer, nullable=False, default=4096)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    def __repr__(self) -> str:
        return f'<AiProviderConfig user={self.user_id} model={self.model}>'
