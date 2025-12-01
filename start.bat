@echo off
chcp 65001 >nul
title ERP管理系统

echo ================================
echo    ERP管理系统启动器
echo ================================
echo.

echo 正在检查Python环境...
python --version >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到Python，请先安装Python 3.8+
    pause
    exit /b 1
)

echo [√] Python环境检查通过
echo.

echo 正在检查依赖包...
python -c "import flask, flask_sqlalchemy, flask_login" >nul 2>&1
if errorlevel 1 (
    echo [警告] 依赖包缺失，正在安装...
    pip install -r requirements.txt
    if errorlevel 1 (
        echo [错误] 依赖包安装失败
        pause
        exit /b 1
    )
)

echo [√] 依赖包检查通过
echo.

echo ================================
echo    启动ERP管理系统
echo ================================
echo 访问地址: http://localhost:5000
echo 默认账户: admin
echo 默认密码: admin123
echo ================================
echo.

python run.py

pause