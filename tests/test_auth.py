def test_login(client):
    """测试用户登录功能"""
    # 测试成功登录
    response = client.post('/login', data={
        'username': 'admin',
        'password': 'Admin@123'
    }, follow_redirects=True)
    assert 'ERP管理系统' in response.get_data(as_text=True)
    assert response.status_code == 200
    
    # 测试失败登录 - 密码错误
    response = client.post('/login', data={
        'username': 'admin',
        'password': 'wrongpassword'
    }, follow_redirects=True)
    assert '用户名或密码错误' in response.get_data(as_text=True)
    
    # 测试失败登录 - 用户名不存在
    response = client.post('/login', data={
        'username': 'nonexistent',
        'password': 'Admin@123'
    }, follow_redirects=True)
    assert '用户名或密码错误' in response.get_data(as_text=True)

def test_logout(authenticated_client):
    """测试用户登出功能"""
    response = authenticated_client.get('/logout', follow_redirects=True)
    assert '登录' in response.get_data(as_text=True)
    assert response.status_code == 200

def test_protected_routes(client):
    """测试受保护的路由"""
    # 测试未登录用户访问受保护路由
    response = client.get('/products')
    assert response.status_code == 302  # 应该重定向到登录页面
    assert '/login' in response.location
    
    response = client.get('/inventory')
    assert response.status_code == 302
    assert '/login' in response.location
    
    response = client.get('/purchases')
    assert response.status_code == 302
    assert '/login' in response.location
    
    response = client.get('/sales')
    assert response.status_code == 302
    assert '/login' in response.location
    
    response = client.get('/reports')
    assert response.status_code == 302
    assert '/login' in response.location
