#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
ERP管理系统启动脚本
"""

import os
import sys
from app import app, db

def main():
    """主函数"""
    # 检查Python版本
    if sys.version_info < (3, 8):
        print("错误：需要Python 3.8或更高版本")
        sys.exit(1)
    
    # 创建数据库表
    with app.app_context():
        try:
            db.create_all()
            
            # 创建默认管理员用户
            from app import User
            admin = User.query.filter_by(username='admin').first()
            if not admin:
                admin = User(
                    username='admin',
                    email='admin@erp.com',
                    role='admin'
                )
                admin.set_password('Admin@123')
                db.session.add(admin)
                db.session.commit()
                print("✓ 创建默认管理员账户: admin / Admin@123")
            
            print("✓ 数据库初始化完成")
            
        except Exception as e:
            print(f"✗ 数据库初始化失败: {e}")
            sys.exit(1)
    
    # 启动信息
    print("\n" + "="*50)
    print("ERP管理系统启动中...")
    print("="*50)
    print(f"访问地址: http://localhost:5000")
    print(f"默认账户: admin")
    print(f"默认密码: admin123")
    print("="*50)
    print("按 Ctrl+C 停止服务器")
    print()
    
    try:
        app.run(
            host='0.0.0.0',
            port=5000,
            debug=False
        )
    except KeyboardInterrupt:
        print("\n服务器已停止")

if __name__ == '__main__':
    main()