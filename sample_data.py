from app import app, db
from app import Report, User
import json

with app.app_context():
    # 获取管理员用户
    admin = User.query.filter_by(username='admin').first()
    if admin:
        # 创建示例报表
        sample_report = Report(
            name='库存分析报表',
            description='分析当前库存状况，包括低库存预警',
            report_type='inventory',
            config=json.dumps({
                'fields': [
                    {'name': 'product_name', 'label': '商品名称'},
                    {'name': 'quantity', 'label': '库存数量'},
                    {'name': 'min_stock', 'label': '最小库存'},
                    {'name': 'status', 'label': '库存状态'}
                ],
                'filters': [],
                'sort_field': 'quantity',
                'sort_order': 'asc'
            }),
            created_by=admin.id
        )
        db.session.add(sample_report)
        
        sales_report = Report(
            name='销售统计报表',
            description='统计销售订单数据',
            report_type='sales',
            config=json.dumps({
                'fields': [
                    {'name': 'order_no', 'label': '订单号'},
                    {'name': 'customer', 'label': '客户'},
                    {'name': 'total_price', 'label': '订单金额'},
                    {'name': 'order_date', 'label': '订单日期'}
                ],
                'filters': [],
                'sort_field': 'order_date',
                'sort_order': 'desc'
            }),
            created_by=admin.id
        )
        db.session.add(sales_report)
        
        db.session.commit()
        print('✓ 示例报表创建成功')
    else:
        print('✗ 未找到管理员用户')