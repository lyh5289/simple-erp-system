# ERP管理系统

一个简单但功能完整的ERP企业资源规划系统，包含商品管理、库存管理、采购管理和销售等核心模块。

## 功能特性

### 核心模块
- **商品管理**：商品信息的增删改查，支持分类、单位、价格等属性
- **库存管理**：实时库存监控，低库存预警，库存更新
- **采购管理**：采购订单创建、确认、收货流程
- **销售管理**：销售订单创建、确认、发货、送达流程

### 系统特性
- 用户认证和权限管理
- 实时数据统计和仪表板
- 库存预警机制
- 订单状态跟踪
- 响应式Web界面
- 分页查询支持

## 技术栈

- **后端**：Flask (Python)
- **数据库**：SQLite
- **前端**：HTML5 + CSS3 + JavaScript
- **UI框架**：自定义CSS（类似Bootstrap）
- **认证**：Flask-Login

## 安装和运行

### 环境要求
- Python 3.8+
- pip包管理器

### 安装步骤

1. 克隆或下载项目到本地
2. 安装依赖包：
   ```bash
   pip install -r requirements.txt
   ```

3. 运行系统：
   ```bash
   python app.py
   ```

4. 打开浏览器访问：`http://localhost:5000`

### 默认账户
- 用户名：`admin`
- 密码：`admin123`

## 使用说明

### 首次使用
1. 登录系统后，首先添加商品信息
2. 设置商品的初始库存
3. 创建采购和销售订单

### 业务流程

#### 采购流程
1. 创建采购订单 → 选择商品和数量 → 确认订单
2. 确认后可进行收货操作 → 自动更新库存

#### 销售流程
1. 创建销售订单 → 选择商品和数量（检查库存）
2. 确认订单 → 发货 → 送达完成

#### 库存管理
1. 系统自动维护库存
2. 当库存低于最小值时显示预警
3. 支持手动调整库存数量

## 数据结构

### 主要数据表
- **User**：用户信息
- **Product**：商品信息
- **Inventory**：库存记录
- **PurchaseOrder**：采购订单
- **PurchaseOrderItem**：采购订单明细
- **SalesOrder**：销售订单
- **SalesOrderItem**：销售订单明细

## 自定义配置

### 修改配置
编辑 `config.py` 文件：
- `SECRET_KEY`：Flask密钥
- `SQLALCHEMY_DATABASE_URI`：数据库连接
- `ITEMS_PER_PAGE`：分页大小

### 扩展功能
系统采用模块化设计，可以轻松添加新功能：
- 财务管理模块
- 报表统计模块
- 客户关系管理
- 供应商管理

## 部署说明

### 生产环境部署
1. 设置合适的密钥和数据库
2. 使用生产级Web服务器（如Gunicorn）
3. 配置反向代理（如Nginx）
4. 设置SSL证书

### Docker部署
创建 `Dockerfile`：
```dockerfile
FROM python:3.9-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
EXPOSE 5000
CMD ["python", "app.py"]
```

## 安全注意事项
- 生产环境中更改默认密钥和账户密码
- 定期备份数据库文件
- 限制网络访问权限
- 更新依赖包版本

## 许可证
MIT License

## 技术支持
如有问题，请检查：
1. Python版本兼容性
2. 依赖包是否正确安装
3. 数据库文件权限
4. 端口是否被占用