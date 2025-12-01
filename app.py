from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, send_file, make_response
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_migrate import Migrate
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from datetime import datetime, date, timedelta
from config import Config
import os
import pandas as pd
import openpyxl
import csv
from io import BytesIO, StringIO
import json
import calendar
import logging

app = Flask(__name__)
app.config.from_object(Config)

db = SQLAlchemy(app)
# migrate = Migrate(app, db)  # 在测试环境中暂时注释掉，避免干扰db.create_all()
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = '请先登录访问此页面'

# 配置日志记录
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('erp_system.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# 确保上传目录存在
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# 数据库模型
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(20), default='user', index=True)  # admin, user
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    last_login_at = db.Column(db.DateTime, nullable=True, index=True)
    password_changed_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    login_attempts = db.Column(db.Integer, default=0)
    locked_until = db.Column(db.DateTime, nullable=True, index=True)
    password_expires_at = db.Column(db.DateTime, default=lambda: datetime.utcnow() + timedelta(days=90), index=True)  # 密码90天过期
    
    def set_password(self, password):
        # 密码强度验证
        if len(password) < 8:
            raise ValueError('密码长度必须至少为8个字符')
        if not any(c.isupper() for c in password):
            raise ValueError('密码必须包含至少一个大写字母')
        if not any(c.islower() for c in password):
            raise ValueError('密码必须包含至少一个小写字母')
        if not any(c.isdigit() for c in password):
            raise ValueError('密码必须包含至少一个数字')
        if not any(not c.isalnum() for c in password):
            raise ValueError('密码必须包含至少一个特殊字符')
        
        self.password_hash = generate_password_hash(password)
        self.password_changed_at = datetime.utcnow()
        self.password_expires_at = datetime.utcnow() + timedelta(days=90)  # 重置密码过期时间
        self.login_attempts = 0  # 重置登录失败次数
        self.locked_until = None  # 解锁账户
    
    def increment_login_attempts(self):
        self.login_attempts += 1
        if self.login_attempts >= 5:  # 5次登录失败后锁定账户
            self.locked_until = datetime.utcnow() + timedelta(minutes=30)  # 锁定30分钟
    
    def reset_login_attempts(self):
        self.login_attempts = 0
        self.locked_until = None
    
    def is_locked(self):
        return self.locked_until and datetime.utcnow() < self.locked_until
    
    def is_password_expired(self):
        return datetime.utcnow() > self.password_expires_at
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), unique=True, nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False, index=True)
    description = db.Column(db.Text)
    category = db.Column(db.String(100), index=True)
    unit = db.Column(db.String(20), default='个')
    price = db.Column(db.Float, default=0.0, index=True)
    min_stock = db.Column(db.Integer, default=0, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, index=True)

class Inventory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False, index=True)
    quantity = db.Column(db.Integer, default=0, index=True)
    location = db.Column(db.String(100), index=True)
    last_updated = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    product = db.relationship('Product', backref=db.backref('inventory', uselist=False))

class PurchaseOrder(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_no = db.Column(db.String(50), unique=True, nullable=False)
    supplier = db.Column(db.String(200), nullable=False)
    total_amount = db.Column(db.Float, default=0.0)
    status = db.Column(db.String(20), default='pending')  # pending, confirmed, received, cancelled
    order_date = db.Column(db.Date, default=date.today)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User', backref='purchase_orders')

class PurchaseOrderItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('purchase_order.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Float, nullable=False)
    total_price = db.Column(db.Float, nullable=False)
    received_quantity = db.Column(db.Integer, default=0)
    order = db.relationship('PurchaseOrder', backref='items')
    product = db.relationship('Product', backref='purchase_items')

class SalesOrder(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_no = db.Column(db.String(50), unique=True, nullable=False)
    customer = db.Column(db.String(200), nullable=False)
    total_amount = db.Column(db.Float, default=0.0)
    status = db.Column(db.String(20), default='pending')  # pending, confirmed, shipped, delivered, cancelled
    order_date = db.Column(db.Date, default=date.today)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User', backref='sales_orders')

class SalesOrderItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('sales_order.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Float, nullable=False)
    total_price = db.Column(db.Float, nullable=False)
    order = db.relationship('SalesOrder', backref='items')
    product = db.relationship('Product', backref='sales_items')

# 报表相关模型
class Report(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    report_type = db.Column(db.String(50), nullable=False)  # inventory, sales, purchase, custom
    config = db.Column(db.Text)  # JSON配置
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    creator = db.relationship('User', backref='reports')

class ReportTemplate(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    table_name = db.Column(db.String(100), nullable=False)
    fields = db.Column(db.Text)  # JSON格式存储字段配置
    filters = db.Column(db.Text)  # JSON格式存储筛选条件
    is_system = db.Column(db.Boolean, default=False)  # 是否为系统模板
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# 权限控制装饰器
def role_required(role):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for('login'))
            if current_user.role != role:
                flash('您没有权限执行此操作')
                logger.warning(f'权限不足: 用户 {current_user.username} 尝试访问需要 {role} 角色的资源')
                return redirect(url_for('index'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# 路由定义
@app.route('/')
@login_required
def index():
    # 获取统计数据
    total_products = Product.query.count()
    
    # 优化低库存商品查询，使用JOIN替代子查询
    low_stock_products = db.session.query(Product).join(Inventory).filter(
        Inventory.quantity <= Product.min_stock
    ).count()
    
    today_purchases = PurchaseOrder.query.filter(
        PurchaseOrder.order_date == date.today()
    ).count()
    
    today_sales = SalesOrder.query.filter(
        SalesOrder.order_date == date.today()
    ).count()
    
    recent_purchases = PurchaseOrder.query.order_by(
        PurchaseOrder.created_at.desc()
    ).limit(5).all()
    
    recent_sales = SalesOrder.query.order_by(
        SalesOrder.created_at.desc()
    ).limit(5).all()
    
    return render_template('index.html', 
                         total_products=total_products,
                         low_stock_products=low_stock_products,
                         today_purchases=today_purchases,
                         today_sales=today_sales,
                         recent_purchases=recent_purchases,
                         recent_sales=recent_sales)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = User.query.filter_by(username=username).first()
        
        if not user:
            logger.warning(f'用户登录失败: 用户名 {username} 不存在')
            flash('用户名或密码错误')
            return render_template('login.html')
        
        # 检查账户是否被锁定
        if user.is_locked():
            locked_time = user.locked_until.strftime('%Y-%m-%d %H:%M:%S')
            logger.warning(f'用户登录失败: 账户 {username} 已被锁定，解锁时间: {locked_time}')
            flash(f'账户已被锁定，请在 {locked_time} 后重试')
            return render_template('login.html')
        
        # 检查密码是否正确
        if user.check_password(password):
            # 检查密码是否过期
            if user.is_password_expired():
                logger.warning(f'用户登录失败: 密码已过期，需要重置密码 - 用户名: {username}')
                flash('您的密码已过期，请联系管理员重置密码')
                return render_template('login.html')
            
            # 登录成功
            user.reset_login_attempts()
            user.last_login_at = datetime.utcnow()
            db.session.commit()
            login_user(user)
            logger.info(f'用户登录成功: {username}')
            next_page = request.args.get('next')
            return redirect(next_page) if next_page else redirect(url_for('index'))
        else:
            # 登录失败，增加失败次数
            user.increment_login_attempts()
            db.session.commit()
            logger.warning(f'用户登录失败: 密码错误 - 用户名: {username}, 失败次数: {user.login_attempts}')
            if user.is_locked():
                locked_time = user.locked_until.strftime('%Y-%m-%d %H:%M:%S')
                flash(f'登录失败次数过多，账户已被锁定，请在 {locked_time} 后重试')
            else:
                remaining_attempts = 5 - user.login_attempts
                flash(f'用户名或密码错误，剩余尝试次数: {remaining_attempts}')
    
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    username = current_user.username
    logout_user()
    logger.info(f'用户登出成功: {username}')
    return redirect(url_for('login'))

# 商品管理路由
@app.route('/products')
@login_required
def products():
    page = request.args.get('page', 1, type=int)
    products = Product.query.paginate(
        page=page, per_page=app.config['ITEMS_PER_PAGE']
    )
    
    # 获取所有分类，用于筛选
    categories = db.session.query(Product.category).filter(
        Product.category.isnot(None), Product.category != ''
    ).distinct().order_by(Product.category).all()
    categories = [cat[0] for cat in categories]
    
    return render_template('products.html', products=products, categories=categories)

@app.route('/product/add', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def add_product():
    if request.method == 'POST':
        try:
            # 基本验证
            if not request.form['code'].strip():
                flash('商品编码不能为空')
                return redirect(url_for('add_product'))
            
            if not request.form['name'].strip():
                flash('商品名称不能为空')
                return redirect(url_for('add_product'))
            
            # 检查商品编码是否已存在
            existing_product = Product.query.filter_by(code=request.form['code']).first()
            if existing_product:
                flash('商品编码已存在')
                return redirect(url_for('add_product'))
            
            # 价格和最小库存必须为非负数
            price = float(request.form.get('price', 0))
            min_stock = int(request.form.get('min_stock', 0))
            
            if price < 0:
                flash('商品价格不能为负数')
                return redirect(url_for('add_product'))
            
            if min_stock < 0:
                flash('最小库存不能为负数')
                return redirect(url_for('add_product'))
            
            product = Product(
                code=request.form['code'].strip(),
                name=request.form['name'].strip(),
                description=request.form.get('description', '').strip(),
                category=request.form.get('category', '').strip(),
                unit=request.form.get('unit', '个').strip(),
                price=price,
                min_stock=min_stock
            )
            db.session.add(product)
            db.session.commit()
            
            # 创建库存记录
            inventory = Inventory(product_id=product.id, quantity=0)
            db.session.add(inventory)
            db.session.commit()
            
            logger.info(f'商品添加成功: {product.name} (编码: {product.code}) - 操作人: {current_user.username}')
            flash('商品添加成功')
            return redirect(url_for('products'))
        except ValueError as e:
            flash(f'输入错误：{str(e)}')
            return redirect(url_for('add_product'))
        except Exception as e:
            db.session.rollback()
            flash(f'添加失败：{str(e)}')
            return redirect(url_for('add_product'))
    
    return render_template('product_form.html', action='添加')

@app.route('/product/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_product(id):
    product = Product.query.get_or_404(id)
    
    if request.method == 'POST':
        try:
            # 基本验证
            if not request.form['code'].strip():
                flash('商品编码不能为空')
                return redirect(url_for('edit_product', id=id))
            
            if not request.form['name'].strip():
                flash('商品名称不能为空')
                return redirect(url_for('edit_product', id=id))
            
            # 检查商品编码是否已被其他商品使用
            existing_product = Product.query.filter(
                Product.code == request.form['code'],
                Product.id != id
            ).first()
            if existing_product:
                flash('商品编码已被其他商品使用')
                return redirect(url_for('edit_product', id=id))
            
            # 价格和最小库存必须为非负数
            price = float(request.form.get('price', 0))
            min_stock = int(request.form.get('min_stock', 0))
            
            if price < 0:
                flash('商品价格不能为负数')
                return redirect(url_for('edit_product', id=id))
            
            if min_stock < 0:
                flash('最小库存不能为负数')
                return redirect(url_for('edit_product', id=id))
            
            product.code = request.form['code'].strip()
            product.name = request.form['name'].strip()
            product.description = request.form.get('description', '').strip()
            product.category = request.form.get('category', '').strip()
            product.unit = request.form.get('unit', '个').strip()
            product.price = price
            product.min_stock = min_stock
            
            db.session.commit()
            logger.info(f'商品更新成功: {product.name} (编码: {product.code}) - 操作人: {current_user.username}')
            flash('商品更新成功')
            return redirect(url_for('products'))
        except ValueError as e:
            flash(f'输入错误：{str(e)}')
            return redirect(url_for('edit_product', id=id))
        except Exception as e:
            db.session.rollback()
            flash(f'更新失败：{str(e)}')
            return redirect(url_for('edit_product', id=id))
    
    return render_template('product_form.html', product=product, action='编辑')

@app.route('/product/delete/<int:id>')
@login_required
@role_required('admin')
def delete_product(id):
    product = Product.query.get_or_404(id)
    product_name = product.name
    product_code = product.code
    try:
        db.session.delete(product)
        db.session.commit()
        logger.info(f'商品删除成功: {product_name} (编码: {product_code}) - 操作人: {current_user.username}')
        flash('商品删除成功')
    except Exception as e:
        db.session.rollback()
        logger.error(f'商品删除失败: {product_name} (编码: {product_code}) - 操作人: {current_user.username} - 错误: {str(e)}')
        # 检查是否是外键约束错误
        if 'foreign key constraint' in str(e).lower() or 'foreign-key' in str(e).lower():
            flash('无法删除该商品，因为它已被用于采购订单或销售订单')
        else:
            flash(f'删除失败：{str(e)}')
    return redirect(url_for('products'))

# 导入/导出API
# 复制商品API
@app.route('/api/products/batch-copy', methods=['POST'])
@login_required
@role_required('admin')
def batch_copy_products():
    try:
        data = request.get_json()
        ids = data.get('ids', [])
        
        if not ids:
            return jsonify({'success': False, 'message': '未提供要复制的商品ID'})
        
        copied = 0
        failed = 0
        errors = []
        
        for id in ids:
            try:
                original = Product.query.get_or_404(id)
                
                # 创建新商品，复制原商品的所有属性
                new_product = Product(
                    code=f"{original.code}_copy",
                    name=f"{original.name}_copy",
                    description=original.description,
                    category=original.category,
                    unit=original.unit,
                    price=original.price,
                    min_stock=original.min_stock
                )
                db.session.add(new_product)
                db.session.flush()
                
                # 创建库存记录
                inventory = Inventory(product_id=new_product.id, quantity=0)
                db.session.add(inventory)
                
                copied += 1
                logger.info(f'批量复制商品成功: 原商品 {original.name} (编码: {original.code}) 复制为 {new_product.name} (编码: {new_product.code}) - 操作人: {current_user.username}')
            except Exception as e:
                failed += 1
                errors.append(f'商品ID {id} 复制失败: {str(e)}')
                logger.error(f'批量复制商品失败: 商品ID {id} - 操作人: {current_user.username} - 错误: {str(e)}')
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': f'成功复制 {copied} 个商品，失败 {failed} 个',
            'copied': copied,
            'failed': failed,
            'errors': errors
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f'批量复制商品失败: {str(e)} - 操作人: {current_user.username}')
        return jsonify({'success': False, 'message': f'批量复制失败: {str(e)}'})

@app.route('/api/products/batch-delete', methods=['POST'])
@login_required
@role_required('admin')
def batch_delete_products():
    try:
        data = request.get_json()
        ids = data.get('ids', [])
        
        if not ids:
            return jsonify({'success': False, 'message': '未提供要删除的商品ID'})
        
        deleted = 0
        failed = 0
        errors = []
        
        for id in ids:
            try:
                product = Product.query.get_or_404(id)
                product_name = product.name
                product_code = product.code
                
                db.session.delete(product)
                deleted += 1
                logger.info(f'批量删除商品成功: {product_name} (编码: {product_code}) - 操作人: {current_user.username}')
            except Exception as e:
                failed += 1
                errors.append(f'商品ID {id} 删除失败: {str(e)}')
                logger.error(f'批量删除商品失败: 商品ID {id} - 操作人: {current_user.username} - 错误: {str(e)}')
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': f'成功删除 {deleted} 个商品，失败 {failed} 个',
            'deleted': deleted,
            'failed': failed,
            'errors': errors
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f'批量删除商品失败: {str(e)} - 操作人: {current_user.username}')
        return jsonify({'success': False, 'message': f'批量删除失败: {str(e)}'})

@app.route('/api/product/copy/<int:id>', methods=['POST'])
@login_required
@role_required('admin')
def copy_product(id):
    try:
        original = Product.query.get_or_404(id)
        
        # 创建新商品，复制原商品的所有属性
        new_product = Product(
            code=f"{original.code}_copy",
            name=f"{original.name}_copy",
            description=original.description,
            category=original.category,
            unit=original.unit,
            price=original.price,
            min_stock=original.min_stock
        )
        db.session.add(new_product)
        db.session.commit()
        
        # 创建库存记录
        inventory = Inventory(product_id=new_product.id, quantity=0)
        db.session.add(inventory)
        db.session.commit()
        
        logger.info(f'商品复制成功: 原商品 {original.name} (编码: {original.code}) 复制为 {new_product.name} (编码: {new_product.code}) - 操作人: {current_user.username}')
        
        return jsonify({'success': True, 'message': '商品复制成功', 'new_id': new_product.id})
    except Exception as e:
        db.session.rollback()
        logger.error(f'商品复制失败: 商品ID {id} - 操作人: {current_user.username} - 错误: {str(e)}')
        return jsonify({'success': False, 'message': f'商品复制失败: {str(e)}'})

@app.route('/api/import/<table_type>', methods=['POST'])
@login_required
@role_required('admin')
def import_data(table_type):
    try:
        if 'file' not in request.files:
            return jsonify({'success': False, 'message': '未提供文件'}), 400
        
        file = request.files['file']
        if file.filename == '':
            return jsonify({'success': False, 'message': '未选择文件'}), 400
        
        # 获取文件扩展名
        file_ext = os.path.splitext(file.filename)[1].lower()
        
        if table_type == 'products':
            if file_ext == '.csv':
                # 处理CSV文件
                stream = StringIO(file.stream.read().decode('utf-8'))
                reader = csv.DictReader(stream)
                data = list(reader)
            elif file_ext == '.json':
                # 处理JSON文件
                data = json.load(file.stream)
            else:
                return jsonify({'success': False, 'message': '不支持的文件格式，仅支持CSV和JSON'}), 400
            
            # 验证和导入数据
            imported = 0
            skipped = 0
            errors = []
            
            for idx, item in enumerate(data, 1):
                try:
                    # 基本验证
                    if not item.get('code') or not item.get('name'):
                        skipped += 1
                        errors.append(f'行 {idx}: 商品编码和名称不能为空')
                        continue
                    
                    # 检查商品编码是否已存在
                    existing = Product.query.filter_by(code=item['code']).first()
                    if existing:
                        skipped += 1
                        errors.append(f'行 {idx}: 商品编码 {item["code"]} 已存在')
                        continue
                    
                    # 创建商品
                    product = Product(
                        code=item['code'].strip(),
                        name=item['name'].strip(),
                        description=item.get('description', '').strip(),
                        category=item.get('category', '').strip(),
                        unit=item.get('unit', '个').strip(),
                        price=float(item.get('price', 0)),
                        min_stock=int(item.get('min_stock', 0))
                    )
                    db.session.add(product)
                    
                    # 创建库存记录
                    inventory = Inventory(product_id=product.id, quantity=int(item.get('quantity', 0)))
                    db.session.add(inventory)
                    
                    imported += 1
                except Exception as e:
                    skipped += 1
                    errors.append(f'行 {idx}: 导入失败 - {str(e)}')
            
            db.session.commit()
            logger.info(f'商品数据导入成功: 导入 {imported} 条，跳过 {skipped} 条 - 操作人: {current_user.username}')
            
            return jsonify({
                'success': True,
                'message': f'成功导入 {imported} 条商品数据，跳过 {skipped} 条',
                'imported': imported,
                'skipped': skipped,
                'errors': errors
            })
        
        return jsonify({'success': False, 'message': '不支持的导入类型'}), 400
        
    except Exception as e:
        db.session.rollback()
        logger.error(f'数据导入失败: {str(e)} - 操作人: {current_user.username}')
        return jsonify({'success': False, 'message': f'导入失败: {str(e)}'}), 500

# 库存管理路由
@app.route('/inventory')
@login_required
def inventory():
    page = request.args.get('page', 1, type=int)
    inventory_list = db.session.query(Product, Inventory).join(
        Inventory, Product.id == Inventory.product_id
    ).paginate(page=page, per_page=app.config['ITEMS_PER_PAGE'])
    
    return render_template('inventory.html', inventory_list=inventory_list)

@app.route('/inventory/update/<int:product_id>', methods=['POST'])
@login_required
@role_required('admin')
def update_inventory(product_id):
    inventory = Inventory.query.filter_by(product_id=product_id).first_or_404()
    new_quantity = int(request.form['quantity'])
    inventory.quantity = new_quantity
    inventory.last_updated = datetime.utcnow()
    db.session.commit()
    flash('库存更新成功')
    return redirect(url_for('inventory'))

# 采购管理路由
@app.route('/purchases')
@login_required
def purchases():
    page = request.args.get('page', 1, type=int)
    orders = PurchaseOrder.query.order_by(
        PurchaseOrder.created_at.desc()
    ).paginate(page=page, per_page=app.config['ITEMS_PER_PAGE'])
    
    return render_template('purchases.html', orders=orders)

# 通用订单创建函数
# 重构重复代码，用于创建采购订单和销售订单
def create_order(order_type, order_data, item_data_list):
    try:
        # 创建订单对象
        if order_type == 'purchase':
            order = PurchaseOrder(
                order_no=f"PO{datetime.now().strftime('%Y%m%d%H%M%S')}",
                supplier=order_data['supplier'],
                total_amount=0.0,
                created_by=order_data['created_by']
            )
        elif order_type == 'sale':
            order = SalesOrder(
                order_no=f"SO{datetime.now().strftime('%Y%m%d%H%M%S')}",
                customer=order_data['customer'],
                total_amount=0.0,
                created_by=order_data['created_by']
            )
        else:
            raise ValueError('不支持的订单类型')
        
        db.session.add(order)
        db.session.flush()
        
        total_amount = 0.0
        
        for item_data in item_data_list:
            if not all([item_data.get('product_id'), item_data.get('quantity'), item_data.get('unit_price')]):
                continue
            
            product_id = int(item_data['product_id'])
            quantity = int(item_data['quantity'])
            unit_price = float(item_data['unit_price'])
            total_price = quantity * unit_price
            total_amount += total_price
            
            # 创建订单项目
            if order_type == 'purchase':
                item = PurchaseOrderItem(
                    order_id=order.id,
                    product_id=product_id,
                    quantity=quantity,
                    unit_price=unit_price,
                    total_price=total_price
                )
            else:  # sale
                # 扣减库存
                inventory = Inventory.query.filter_by(product_id=product_id).first()
                if inventory:
                    inventory.quantity -= quantity
                    inventory.last_updated = datetime.utcnow()
                
                item = SalesOrderItem(
                    order_id=order.id,
                    product_id=product_id,
                    quantity=quantity,
                    unit_price=unit_price,
                    total_price=total_price
                )
            
            db.session.add(item)
        
        order.total_amount = total_amount
        db.session.commit()
        
        return order
    except Exception as e:
        db.session.rollback()
        raise e

@app.route('/purchase/add', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def add_purchase():
    if request.method == 'POST':
        # 准备订单数据
        order_data = {
            'supplier': request.form['supplier'],
            'created_by': current_user.id
        }
        
        # 准备订单项目数据
        products = request.form.getlist('product_id')
        quantities = request.form.getlist('quantity')
        unit_prices = request.form.getlist('unit_price')
        
        item_data_list = []
        for i, product_id in enumerate(products):
            item_data_list.append({
                'product_id': product_id,
                'quantity': quantities[i],
                'unit_price': unit_prices[i]
            })
        
        # 创建订单
        try:
            create_order('purchase', order_data, item_data_list)
            flash('采购订单创建成功')
            return redirect(url_for('purchases'))
        except Exception as e:
            flash(f'采购订单创建失败: {str(e)}')
            logger.error(f'采购订单创建失败: {str(e)} - 操作人: {current_user.username}')
    
    products = Product.query.all()
    return render_template('purchase_form.html', products=products, action='创建')

@app.route('/purchase/confirm/<int:id>')
@login_required
def confirm_purchase(id):
    order = PurchaseOrder.query.get_or_404(id)
    order.status = 'confirmed'
    db.session.commit()
    flash('采购订单已确认')
    return redirect(url_for('purchases'))

@app.route('/purchase/receive/<int:id>')
@login_required
def receive_purchase(id):
    order = PurchaseOrder.query.get_or_404(id)
    
    if order.status != 'confirmed':
        flash('只能接收已确认的订单')
        return redirect(url_for('purchases'))
    
    # 更新库存
    for item in order.items:
        inventory = Inventory.query.filter_by(product_id=item.product_id).first()
        if inventory:
            inventory.quantity += item.quantity
            inventory.last_updated = datetime.utcnow()
        
        item.received_quantity = item.quantity
    
    order.status = 'received'
    db.session.commit()
    flash('采购订单已收货，库存已更新')
    return redirect(url_for('purchases'))

# 销售管理路由
@app.route('/sales')
@login_required
def sales():
    page = request.args.get('page', 1, type=int)
    orders = SalesOrder.query.order_by(
        SalesOrder.created_at.desc()
    ).paginate(page=page, per_page=app.config['ITEMS_PER_PAGE'])
    
    return render_template('sales.html', orders=orders)

@app.route('/sale/add', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def add_sale():
    if request.method == 'POST':
        # 检查库存
        products = request.form.getlist('product_id')
        quantities = request.form.getlist('quantity')
        
        for i, product_id in enumerate(products):
            if product_id and quantities[i]:
                inventory = Inventory.query.filter_by(product_id=int(product_id)).first()
                if inventory and inventory.quantity < int(quantities[i]):
                    product = Product.query.get(int(product_id))
                    flash(f'商品 {product.name} 库存不足')
                    products_list = Product.query.all()
                    return render_template('sale_form.html', products=products_list, action='创建')
        
        # 准备订单数据
        order_data = {
            'customer': request.form['customer'],
            'created_by': current_user.id
        }
        
        # 准备订单项目数据
        unit_prices = request.form.getlist('unit_price')
        
        item_data_list = []
        for i, product_id in enumerate(products):
            item_data_list.append({
                'product_id': product_id,
                'quantity': quantities[i],
                'unit_price': unit_prices[i] if i < len(unit_prices) else None
            })
        
        # 创建订单
        try:
            create_order('sale', order_data, item_data_list)
            flash('销售订单创建成功')
            return redirect(url_for('sales'))
        except Exception as e:
            flash(f'销售订单创建失败: {str(e)}')
            logger.error(f'销售订单创建失败: {str(e)} - 操作人: {current_user.username}')
    
    products = Product.query.all()
    return render_template('sale_form.html', products=products, action='创建')

@app.route('/sale/confirm/<int:id>')
@login_required
def confirm_sale(id):
    order = SalesOrder.query.get_or_404(id)
    order.status = 'confirmed'
    db.session.commit()
    flash('销售订单已确认')
    return redirect(url_for('sales'))

@app.route('/sale/ship/<int:id>')
@login_required
def ship_sale(id):
    order = SalesOrder.query.get_or_404(id)
    order.status = 'shipped'
    db.session.commit()
    flash('销售订单已发货')
    return redirect(url_for('sales'))

@app.route('/sale/deliver/<int:id>')
@login_required
def deliver_sale(id):
    order = SalesOrder.query.get_or_404(id)
    order.status = 'delivered'
    db.session.commit()
    flash('销售订单已送达')
    return redirect(url_for('sales'))

# API路由 - 获取采购订单详情
@app.route('/purchase/details/<int:id>')
@login_required
def purchase_details(id):
    order = PurchaseOrder.query.get_or_404(id)
    
    status_map = {
        'pending': '待确认',
        'confirmed': '已确认',
        'received': '已收货',
        'cancelled': '已取消'
    }
    
    items_data = []
    for item in order.items:
        items_data.append({
            'product_name': item.product.name,
            'quantity': item.quantity,
            'unit_price': item.unit_price,
            'total_price': item.total_price,
            'received_quantity': item.received_quantity
        })
    
    return jsonify({
        'order_no': order.order_no,
        'supplier': order.supplier,
        'total_amount': order.total_amount,
        'order_date': order.order_date.strftime('%Y-%m-%d'),
        'status': order.status,
        'status_text': status_map.get(order.status, order.status),
        'items': items_data
    })

# API路由 - 获取销售订单详情
@app.route('/sale/details/<int:id>')
@login_required
def sale_details(id):
    order = SalesOrder.query.get_or_404(id)
    
    status_map = {
        'pending': '待确认',
        'confirmed': '已确认',
        'shipped': '已发货',
        'delivered': '已送达',
        'cancelled': '已取消'
    }
    
    items_data = []
    for item in order.items:
        items_data.append({
            'product_name': item.product.name,
            'quantity': item.quantity,
            'unit_price': item.unit_price,
            'total_price': item.total_price
        })
    
    return jsonify({
        'order_no': order.order_no,
        'customer': order.customer,
        'total_amount': order.total_amount,
        'order_date': order.order_date.strftime('%Y-%m-%d'),
        'status': order.status,
        'status_text': status_map.get(order.status, order.status),
        'items': items_data
    })

# API路由 - 批量复制采购订单
@app.route('/api/purchases/batch-copy', methods=['POST'])
@login_required
@role_required('admin')
def batch_copy_purchases():
    try:
        data = request.get_json()
        ids = data.get('ids', [])
        
        if not ids:
            return jsonify({'success': False, 'message': '未提供要复制的订单ID'})
        
        copied = 0
        failed = 0
        errors = []
        
        for id in ids:
            try:
                original_order = PurchaseOrder.query.get_or_404(id)
                
                # 创建新订单
                new_order = PurchaseOrder(
                    order_no=f"PO{datetime.now().strftime('%Y%m%d%H%M%S')}_{copied+1}",
                    supplier=original_order.supplier,
                    total_amount=original_order.total_amount,
                    status='pending',  # 新订单状态为待确认
                    order_date=date.today(),
                    created_by=current_user.id
                )
                db.session.add(new_order)
                db.session.flush()
                
                # 复制订单项目
                for original_item in original_order.items:
                    new_item = PurchaseOrderItem(
                        order_id=new_order.id,
                        product_id=original_item.product_id,
                        quantity=original_item.quantity,
                        unit_price=original_item.unit_price,
                        total_price=original_item.total_price,
                        received_quantity=0  # 新订单收货数量为0
                    )
                    db.session.add(new_item)
                
                copied += 1
                logger.info(f'批量复制采购订单成功: 原订单 {original_order.order_no} 复制为 {new_order.order_no} - 操作人: {current_user.username}')
            except Exception as e:
                failed += 1
                errors.append(f'订单ID {id} 复制失败: {str(e)}')
                logger.error(f'批量复制采购订单失败: 订单ID {id} - 操作人: {current_user.username} - 错误: {str(e)}')
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': f'成功复制 {copied} 个订单，失败 {failed} 个',
            'copied': copied,
            'failed': failed,
            'errors': errors
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f'批量复制采购订单失败: {str(e)} - 操作人: {current_user.username}')
        return jsonify({'success': False, 'message': f'批量复制失败: {str(e)}'})

# 数据导出功能，支持Excel、CSV和JSON格式
@app.route('/export/<table_type>')
@login_required
def export_data(table_type):
    try:
        # 获取导出参数
        selected_ids = request.args.get('ids', '').split(',')
        selected_ids = [int(id) for id in selected_ids if id.isdigit()]
        export_format = request.args.get('format', 'xlsx').lower()
        
        # 准备数据
        data = []
        headers = []
        
        if table_type == 'products':
            query = db.session.query(Product, Inventory).join(Inventory)
            if selected_ids and selected_ids != [0]:
                query = query.filter(Product.id.in_(selected_ids))
            
            for product, inventory in query.all():
                item = {
                    '商品编码': product.code,
                    '商品名称': product.name,
                    '分类': product.category or '',
                    '单位': product.unit,
                    '单价': product.price,
                    '最小库存': product.min_stock,
                    '当前库存': inventory.quantity,
                    '创建时间': product.created_at.strftime('%Y-%m-%d %H:%M:%S')
                }
                data.append(item)
                if not headers:
                    headers = list(item.keys())
            
        elif table_type == 'purchases':
            query = db.session.query(PurchaseOrder, PurchaseOrderItem, Product).join(
                PurchaseOrderItem, PurchaseOrder.id == PurchaseOrderItem.order_id
            ).join(
                Product, PurchaseOrderItem.product_id == Product.id
            )
            if selected_ids and selected_ids != [0]:
                query = query.filter(PurchaseOrder.id.in_(selected_ids))
            
            for order, item, product in query.all():
                data_item = {
                    '订单号': order.order_no,
                    '供应商': order.supplier,
                    '商品名称': product.name,
                    '商品编码': product.code,
                    '数量': item.quantity,
                    '单价': item.unit_price,
                    '小计': item.total_price,
                    '已收货数量': item.received_quantity,
                    '订单状态': order.status,
                    '订单日期': order.order_date.strftime('%Y-%m-%d'),
                    '创建时间': order.created_at.strftime('%Y-%m-%d %H:%M:%S')
                }
                data.append(data_item)
                if not headers:
                    headers = list(data_item.keys())
            
        elif table_type == 'sales':
            query = db.session.query(SalesOrder, SalesOrderItem, Product).join(
                SalesOrderItem, SalesOrder.id == SalesOrderItem.order_id
            ).join(
                Product, SalesOrderItem.product_id == Product.id
            )
            if selected_ids and selected_ids != [0]:
                query = query.filter(SalesOrder.id.in_(selected_ids))
            
            for order, item, product in query.all():
                data_item = {
                    '订单号': order.order_no,
                    '客户': order.customer,
                    '商品名称': product.name,
                    '商品编码': product.code,
                    '数量': item.quantity,
                    '单价': item.unit_price,
                    '小计': item.total_price,
                    '订单状态': order.status,
                    '订单日期': order.order_date.strftime('%Y-%m-%d'),
                    '创建时间': order.created_at.strftime('%Y-%m-%d %H:%M:%S')
                }
                data.append(data_item)
                if not headers:
                    headers = list(data_item.keys())
            
        elif table_type == 'inventory':
            query = db.session.query(Product, Inventory).join(
                Inventory, Product.id == Inventory.product_id
            )
            if selected_ids and selected_ids != [0]:
                query = query.filter(Product.id.in_(selected_ids))
            
            for product, inventory in query.all():
                data_item = {
                    '商品编码': product.code,
                    '商品名称': product.name,
                    '分类': product.category or '',
                    '单位': product.unit,
                    '当前库存': inventory.quantity,
                    '最小库存': product.min_stock,
                    '库存状态': '充足' if inventory.quantity > product.min_stock else '不足',
                    '存放位置': inventory.location or '',
                    '最后更新': inventory.last_updated.strftime('%Y-%m-%d %H:%M:%S')
                }
                data.append(data_item)
                if not headers:
                    headers = list(data_item.keys())
        
        # 根据格式导出数据
        output = BytesIO()
        filename = f"ERP导出_{table_type}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        
        if export_format == 'xlsx':
            # Excel格式
            df = pd.DataFrame(data)
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                df.to_excel(writer, sheet_name='数据', index=False)
            output.seek(0)
            filename += '.xlsx'
            mimetype = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        
        elif export_format == 'csv':
            # CSV格式
            if data:
                df = pd.DataFrame(data)
                df.to_csv(output, index=False, encoding='utf-8-sig')
            output.seek(0)
            filename += '.csv'
            mimetype = 'text/csv'
        
        elif export_format == 'json':
            # JSON格式
            json_data = json.dumps(data, ensure_ascii=False, indent=2)
            output.write(json_data.encode('utf-8'))
            output.seek(0)
            filename += '.json'
            mimetype = 'application/json'
        
        else:
            flash(f'不支持的导出格式：{export_format}')
            return redirect(request.referrer or url_for('index'))
        
        logger.info(f'数据导出成功: {table_type} - {export_format} - 导出 {len(data)} 条 - 操作人: {current_user.username}')
        
        return send_file(
            output,
            as_attachment=True,
            download_name=filename,
            mimetype=mimetype
        )
        
    except Exception as e:
        logger.error(f'数据导出失败: {table_type} - {str(e)} - 操作人: {current_user.username}')
        flash(f'导出失败：{str(e)}')
        return redirect(request.referrer or url_for('index'))

# 报表管理路由
@app.route('/reports')
@login_required
def reports():
    reports = Report.query.order_by(Report.created_at.desc()).all()
    return render_template('reports.html', reports=reports)

@app.route('/report/create')
@login_required
def create_report():
    return render_template('report_create.html')

@app.route('/report/save', methods=['POST'])
@login_required
def save_report():
    report = Report(
        name=request.form['name'],
        description=request.form.get('description'),
        report_type=request.form['report_type'],
        config=request.form['config'],
        created_by=current_user.id
    )
    db.session.add(report)
    db.session.commit()
    flash('报表创建成功')
    return redirect(url_for('reports'))

@app.route('/report/view/<int:id>')
@login_required
def view_report(id):
    report = Report.query.get_or_404(id)
    config = json.loads(report.config) if report.config else {}
    
    # 根据配置生成报表数据
    data = generate_report_data(report.report_type, config)
    
    return render_template('report_view.html', report=report, data=data, config=config)

@app.route('/report/template', methods=['GET', 'POST'])
@login_required
def report_template():
    if request.method == 'POST':
        try:
            data = request.get_json()
            template = ReportTemplate(
                name=data.get('template_name'),
                table_name=data.get('template_type'),
                fields=data.get('fields', ''),
                filters=data.get('config', '{}')
            )
            db.session.add(template)
            db.session.commit()
            return jsonify({'success': True, 'template_id': template.id})
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'error': str(e)}), 500
    
    # GET请求：获取所有模板
    templates = ReportTemplate.query.order_by(ReportTemplate.created_at.desc()).all()
    return render_template('report_template.html', templates=templates)

# 报表数据生成函数
def generate_report_data(report_type, config):
    if report_type == 'inventory':
        query = db.session.query(Product, Inventory).join(
            Inventory, Product.id == Inventory.product_id
        )
        
        # 应用筛选条件
        if 'category' in config:
            query = query.filter(Product.category == config['category'])
        if 'low_stock' in config and config['low_stock']:
            query = query.filter(Inventory.quantity <= Product.min_stock)
        
        data = []
        for product, inventory in query.all():
            data.append({
                'product_code': product.code,
                'product_name': product.name,
                'category': product.category or '',
                'quantity': inventory.quantity,
                'min_stock': product.min_stock,
                'status': '充足' if inventory.quantity > product.min_stock else '不足'
            })
        return data
    
    elif report_type == 'sales':
        query = db.session.query(SalesOrder, SalesOrderItem, Product).join(
            SalesOrderItem, SalesOrder.id == SalesOrderItem.order_id
        ).join(
            Product, SalesOrderItem.product_id == Product.id
        )
        
        # 日期范围筛选
        if 'start_date' in config:
            query = query.filter(SalesOrder.order_date >= config['start_date'])
        if 'end_date' in config:
            query = query.filter(SalesOrder.order_date <= config['end_date'])
        
        data = []
        for order, item, product in query.all():
            data.append({
                'order_no': order.order_no,
                'customer': order.customer,
                'product_name': product.name,
                'quantity': item.quantity,
                'total_price': item.total_price,
                'order_date': order.order_date.strftime('%Y-%m-%d'),
                'status': order.status
            })
        return data
    
    elif report_type == 'purchase':
        query = db.session.query(PurchaseOrder, PurchaseOrderItem, Product).join(
            PurchaseOrderItem, PurchaseOrder.id == PurchaseOrderItem.order_id
        ).join(
            Product, PurchaseOrderItem.product_id == Product.id
        )
        
        # 日期范围筛选
        if 'start_date' in config:
            query = query.filter(PurchaseOrder.order_date >= config['start_date'])
        if 'end_date' in config:
            query = query.filter(PurchaseOrder.order_date <= config['end_date'])
        
        data = []
        for order, item, product in query.all():
            data.append({
                'order_no': order.order_no,
                'supplier': order.supplier,
                'product_name': product.name,
                'quantity': item.quantity,
                'total_price': item.total_price,
                'received_quantity': item.received_quantity,
                'order_date': order.order_date.strftime('%Y-%m-%d'),
                'status': order.status
            })
        return data
    
    return []

# API路由 - 获取报表配置
@app.route('/api/report-fields/<table_type>')
@login_required
def api_report_fields(table_type):
    field_configs = {
        'products': {
            'fields': [
                {'name': 'code', 'label': '商品编码', 'type': 'text'},
                {'name': 'name', 'label': '商品名称', 'type': 'text'},
                {'name': 'category', 'label': '分类', 'type': 'select', 'options': []},
                {'name': 'unit', 'label': '单位', 'type': 'select', 'options': ['个', '件', '箱', 'kg', 'L']},
                {'name': 'price', 'label': '价格', 'type': 'number'},
                {'name': 'min_stock', 'label': '最小库存', 'type': 'number'}
            ]
        },
        'inventory': {
            'fields': [
                {'name': 'product_code', 'label': '商品编码', 'type': 'text'},
                {'name': 'product_name', 'label': '商品名称', 'type': 'text'},
                {'name': 'quantity', 'label': '库存数量', 'type': 'number'},
                {'name': 'min_stock', 'label': '最小库存', 'type': 'number'},
                {'name': 'status', 'label': '库存状态', 'type': 'select', 'options': ['充足', '不足']}
            ]
        },
        'sales': {
            'fields': [
                {'name': 'order_no', 'label': '订单号', 'type': 'text'},
                {'name': 'customer', 'label': '客户', 'type': 'text'},
                {'name': 'product_name', 'label': '商品名称', 'type': 'text'},
                {'name': 'quantity', 'label': '数量', 'type': 'number'},
                {'name': 'total_price', 'label': '总金额', 'type': 'number'},
                {'name': 'status', 'label': '状态', 'type': 'select', 'options': ['待确认', '已确认', '已发货', '已送达', '已取消']},
                {'name': 'order_date', 'label': '订单日期', 'type': 'date'}
            ]
        },
        'purchases': {
            'fields': [
                {'name': 'order_no', 'label': '订单号', 'type': 'text'},
                {'name': 'supplier', 'label': '供应商', 'type': 'text'},
                {'name': 'product_name', 'label': '商品名称', 'type': 'text'},
                {'name': 'quantity', 'label': '数量', 'type': 'number'},
                {'name': 'total_price', 'label': '总金额', 'type': 'number'},
                {'name': 'status', 'label': '状态', 'type': 'select', 'options': ['待确认', '已确认', '已收货', '已取消']},
                {'name': 'order_date', 'label': '订单日期', 'type': 'date'}
            ]
        }
    }
    
    # 动态获取分类选项
    if table_type == 'products' and field_configs.get('products'):
        categories = db.session.query(Product.category).filter(Product.category.isnot(None)).distinct().all()
        field_configs['products']['fields'][2]['options'] = [cat[0] for cat in categories]
    
    return jsonify(field_configs.get(table_type, {'fields': []}))

# API路由 - 获取数据预览
@app.route('/api/data-preview/<table_type>')
@login_required
def api_data_preview(table_type):
    limit = request.args.get('limit', 10, type=int)
    
    if table_type == 'products':
        items = Product.query.limit(limit).all()
        data = [
            {
                'id': item.id,
                'code': item.code,
                'name': item.name,
                'category': item.category or '',
                'unit': item.unit,
                'price': item.price,
                'min_stock': item.min_stock
            } for item in items
        ]
    
    elif table_type == 'inventory':
        query = db.session.query(Product, Inventory).join(
            Inventory, Product.id == Inventory.product_id
        ).limit(limit)
        data = [
            {
                'id': product.id,
                'product_code': product.code,
                'product_name': product.name,
                'quantity': inventory.quantity,
                'min_stock': product.min_stock
            } for product, inventory in query
        ]
    
    elif table_type == 'sales':
        query = db.session.query(SalesOrder, SalesOrderItem, Product).join(
            SalesOrderItem, SalesOrder.id == SalesOrderItem.order_id
        ).join(
            Product, SalesOrderItem.product_id == Product.id
        ).limit(limit)
        data = [
            {
                'id': order.id,
                'order_no': order.order_no,
                'customer': order.customer,
                'product_name': product.name,
                'quantity': item.quantity,
                'total_price': item.total_price,
                'status': order.status,
                'order_date': order.order_date.strftime('%Y-%m-%d')
            } for order, item, product in query
        ]
    
    elif table_type == 'purchases':
        query = db.session.query(PurchaseOrder, PurchaseOrderItem, Product).join(
            PurchaseOrderItem, PurchaseOrder.id == PurchaseOrderItem.order_id
        ).join(
            Product, PurchaseOrderItem.product_id == Product.id
        ).limit(limit)
        data = [
            {
                'id': order.id,
                'order_no': order.order_no,
                'supplier': order.supplier,
                'product_name': product.name,
                'quantity': item.quantity,
                'total_price': item.total_price,
                'status': order.status,
                'order_date': order.order_date.strftime('%Y-%m-%d')
            } for order, item, product in query
        ]
    
    else:
        data = []
    
    return jsonify({'data': data})

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        
        # 创建默认管理员用户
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
    
    app.run(debug=True)