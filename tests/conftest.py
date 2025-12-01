import pytest
from app import app, db, User
from flask_login import login_user

@pytest.fixture
def client():
    """创建测试客户端"""
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['WTF_CSRF_ENABLED'] = False
    
    with app.test_client() as client:
        with app.app_context():
            # 先删除所有表，确保新添加的列被正确创建
            db.drop_all()
            db.create_all()
            # 创建测试用户
            admin = User(
                username='admin',
                email='admin@test.com',
                role='admin'
            )
            admin.set_password('Admin@123')
            db.session.add(admin)
            db.session.commit()
        yield client
        with app.app_context():
            db.drop_all()

@pytest.fixture
def authenticated_client(client):
    """创建已认证的测试客户端"""
    with app.app_context():
        user = User.query.filter_by(username='admin').first()
        # 使用client.post模拟登录
        client.post('/login', data={
            'username': 'admin',
            'password': 'Admin@123'
        }, follow_redirects=True)
    return client
