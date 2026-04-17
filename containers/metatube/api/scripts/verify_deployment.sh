#!/bin/bash
# 部署验证脚本
# 用于验证新功能是否正确部署

echo "======================================================================"
echo "部署验证脚本"
echo "======================================================================"
echo ""

# 设置 API 基础 URL
API_BASE="${API_BASE:-https://api.icepig.top}"
TEST_CODE="${TEST_CODE:-IPZZ-778}"

echo "API 基础 URL: $API_BASE"
echo "测试番号: $TEST_CODE"
echo ""

# 颜色定义
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# 测试函数
test_endpoint() {
    local name=$1
    local url=$2
    local expected=$3
    
    echo "----------------------------------------------------------------------"
    echo "测试: $name"
    echo "URL: $url"
    echo ""
    
    response=$(curl -s -w "\n%{http_code}" "$url")
    http_code=$(echo "$response" | tail -n1)
    body=$(echo "$response" | sed '$d')
    
    if [ "$http_code" = "200" ]; then
        echo -e "${GREEN}✓ HTTP 状态码: $http_code${NC}"
        
        if [ -n "$expected" ]; then
            if echo "$body" | grep -q "$expected"; then
                echo -e "${GREEN}✓ 包含期望字段: $expected${NC}"
            else
                echo -e "${RED}✗ 缺少期望字段: $expected${NC}"
                return 1
            fi
        fi
        
        # 美化输出 JSON（如果安装了 jq）
        if command -v jq &> /dev/null; then
            echo ""
            echo "响应预览:"
            echo "$body" | jq '.' | head -n 20
            echo "..."
        fi
        
        return 0
    else
        echo -e "${RED}✗ HTTP 状态码: $http_code${NC}"
        echo "响应: $body"
        return 1
    fi
}

# 测试计数器
total_tests=0
passed_tests=0

# 测试 1: 健康检查
total_tests=$((total_tests + 1))
if test_endpoint "健康检查" "$API_BASE/health" "ok"; then
    passed_tests=$((passed_tests + 1))
fi
echo ""

# 测试 2: 电影 API（最重要）
total_tests=$((total_tests + 1))
echo "----------------------------------------------------------------------"
echo "测试: 电影 API（包含新功能）"
echo "URL: $API_BASE/v1/movies/$TEST_CODE"
echo ""

response=$(curl -s "$API_BASE/v1/movies/$TEST_CODE")

# 检查关键字段
has_bestcover=$(echo "$response" | grep -o '"bestcover"' | wc -l)
has_actors=$(echo "$response" | grep -o '"actors"' | wc -l)
has_actors_original=$(echo "$response" | grep -o '"actors_original"' | wc -l)

echo "检查新增字段:"
if [ "$has_bestcover" -gt 0 ]; then
    echo -e "${GREEN}✓ bestcover 字段存在${NC}"
    
    # 提取 bestcover 信息
    if command -v jq &> /dev/null; then
        bestcover_url=$(echo "$response" | jq -r '.bestcover.url // empty')
        bestcover_resolution=$(echo "$response" | jq -r '.bestcover.resolution // empty')
        if [ -n "$bestcover_url" ]; then
            echo "  URL: $bestcover_url"
            echo "  分辨率: $bestcover_resolution"
        fi
    fi
else
    echo -e "${RED}✗ bestcover 字段缺失${NC}"
fi

if [ "$has_actors" -gt 0 ]; then
    echo -e "${GREEN}✓ actors 字段存在${NC}"
    
    # 提取 actors 信息
    if command -v jq &> /dev/null; then
        actors=$(echo "$response" | jq -r '.actors // empty')
        echo "  映射后: $actors"
    fi
else
    echo -e "${RED}✗ actors 字段缺失${NC}"
fi

if [ "$has_actors_original" -gt 0 ]; then
    echo -e "${GREEN}✓ actors_original 字段存在${NC}"
    
    # 提取 actors_original 信息
    if command -v jq &> /dev/null; then
        actors_original=$(echo "$response" | jq -r '.actors_original // empty')
        echo "  原始: $actors_original"
    fi
else
    echo -e "${RED}✗ actors_original 字段缺失${NC}"
fi

# 检查演员映射是否生效
if command -v jq &> /dev/null; then
    actors=$(echo "$response" | jq -r '.actors[0] // empty')
    actors_original=$(echo "$response" | jq -r '.actors_original[0] // empty')
    
    if [ -n "$actors" ] && [ -n "$actors_original" ] && [ "$actors" != "$actors_original" ]; then
        echo -e "${GREEN}✓ 演员名称映射生效: $actors_original → $actors${NC}"
    elif [ -n "$actors" ] && [ -n "$actors_original" ] && [ "$actors" = "$actors_original" ]; then
        echo -e "${YELLOW}⚠ 演员名称未映射（可能在 CSV 中没有对应映射）${NC}"
    fi
fi

if [ "$has_bestcover" -gt 0 ] && [ "$has_actors" -gt 0 ] && [ "$has_actors_original" -gt 0 ]; then
    passed_tests=$((passed_tests + 1))
    echo -e "${GREEN}✓ 电影 API 测试通过${NC}"
else
    echo -e "${RED}✗ 电影 API 测试失败${NC}"
fi
echo ""

# 测试 3: 测试端点（可选）
if curl -s "$API_BASE/test_best_cover?code=$TEST_CODE" > /dev/null 2>&1; then
    total_tests=$((total_tests + 1))
    if test_endpoint "最优封面选择测试" "$API_BASE/test_best_cover?code=$TEST_CODE" "best_cover"; then
        passed_tests=$((passed_tests + 1))
    fi
    echo ""
fi

if curl -s "$API_BASE/test_actor_mapping" > /dev/null 2>&1; then
    total_tests=$((total_tests + 1))
    if test_endpoint "演员映射测试" "$API_BASE/test_actor_mapping" "actors"; then
        passed_tests=$((passed_tests + 1))
    fi
    echo ""
fi

# 总结
echo "======================================================================"
echo "测试总结"
echo "======================================================================"
echo ""
echo "总测试数: $total_tests"
echo "通过: $passed_tests"
echo "失败: $((total_tests - passed_tests))"
echo ""

if [ "$passed_tests" -eq "$total_tests" ]; then
    echo -e "${GREEN}✓ 所有测试通过！部署成功！${NC}"
    exit 0
else
    echo -e "${RED}✗ 部分测试失败，请检查日志${NC}"
    exit 1
fi
