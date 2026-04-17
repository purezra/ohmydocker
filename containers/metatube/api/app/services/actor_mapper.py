"""
演员名称映射服务
将演员的日文名映射为常用中文名

功能：
1. 从元数据中选择最长的非空 actors 字段
2. 使用 data/actor_alias.csv 字典映射为常用名
3. 支持多对一映射（多个日文名映射到同一个常用名）
4. 自动合并重复的映射结果
"""
import os
import csv
import logging
from typing import Dict, Any, List, Optional, Set

logger = logging.getLogger(__name__)


class ActorMapper:
    """演员名称映射器（支持多对一映射）"""
    
    def __init__(self, csv_path: Optional[str] = None):
        """
        初始化映射器
        
        Args:
            csv_path: CSV字典文件路径，默认为 data/actor_alias.csv
        """
        if csv_path is None:
            # 默认路径：项目根目录下的 data/actor_alias.csv
            csv_path = os.path.join(
                os.path.dirname(__file__), '..', '..', 'data', 'actor_alias.csv'
            )
        
        self.csv_path = csv_path
        self.alias_map: Dict[str, str] = {}  # 单个日文名 -> 中文名
        self.multi_to_one_count = 0  # 多对一映射的数量
        self.load_alias_map()
    
    def load_alias_map(self):
        """
        加载演员别名映射表
        
        CSV格式支持两种：
        1. 单对一：架乃ゆら,架乃由罗
        2. 多对一：田中檸檬,田中レモン, 楓カレン, 楓花戀, 枫花恋,田中柠檬
        
        多对一格式说明：
        - 自动识别包含多个日文名的行（用逗号或其他符号分隔）
        - 支持多种分隔符：逗号、&&、多个逗号等
        - 自动清理空白和无效字符
        - 最后一个有效名称作为中文名
        
        注意：为了避免 CSV 解析问题，建议使用引号包裹多个名称：
        "田中檸檬,田中レモン, 楓カレン",田中柠檬
        """
        if not os.path.exists(self.csv_path):
            logger.warning(f"[ActorMapper] CSV file not found: {self.csv_path}")
            return
        
        try:
            # 使用更灵活的方式读取 CSV，支持多种编码
            encodings = ['utf-8', 'utf-8-sig', 'gbk', 'gb2312']
            lines = None
            
            for encoding in encodings:
                try:
                    with open(self.csv_path, 'r', encoding=encoding) as f:
                        lines = f.readlines()
                    break
                except UnicodeDecodeError:
                    continue
            
            if lines is None:
                logger.error(f"[ActorMapper] Failed to read CSV with any supported encoding")
                return
            
            # 跳过标题行
            if not lines:
                return
            
            header = lines[0].strip()
            if 'japanese_name' not in header or 'common_name' not in header:
                logger.error(f"[ActorMapper] CSV must have 'japanese_name' and 'common_name' columns")
                return
            
            # 处理每一行
            for line_num, line in enumerate(lines[1:], start=2):
                line = line.strip()
                if not line:
                    continue
                
                # 解析这一行
                japanese_names, common_name = self._parse_csv_line(line)
                
                if not japanese_names or not common_name:
                    continue
                
                if len(japanese_names) > 1:
                    # 多对一映射
                    for name in japanese_names:
                        self.alias_map[name] = common_name
                    
                    self.multi_to_one_count += 1
                    logger.debug(f"[ActorMapper] Multi-to-one mapping (line {line_num}): {japanese_names} -> {common_name}")
                else:
                    # 单对一映射
                    self.alias_map[japanese_names[0]] = common_name
            
            logger.info(f"[ActorMapper] Loaded {len(self.alias_map)} actor aliases from {self.csv_path}")
            logger.info(f"[ActorMapper] Including {self.multi_to_one_count} multi-to-one mappings")
            
        except Exception as e:
            logger.error(f"[ActorMapper] Failed to load CSV: {e}")
    
    def _parse_csv_line(self, line: str) -> tuple:
        """
        解析 CSV 行，提取日文名和中文名
        
        支持的格式：
        1. 简单格式：架乃ゆら,架乃由罗
        2. 引号格式："田中檸檬,田中レモン",田中柠檬
        3. 三引号格式：三个双引号包裹的多个名称
        4. 多个名称：田中檸檬,田中レモン, 楓カレン,田中柠檬
        
        策略：
        - 先处理引号（单引号或三引号）
        - 找到最后一个逗号，作为分隔符
        - 最后一个逗号之前的是日文名（可能有多个）
        - 最后一个逗号之后的是中文名
        
        Args:
            line: CSV 行
            
        Returns:
            (日文名列表, 中文名)
        """
        # 处理三个双引号的情况
        if line.startswith('"""') and '""",' in line:
            # 格式："""名称1, 名称2""",中文名
            parts = line.split('""",', 1)
            if len(parts) == 2:
                japanese_part = parts[0].replace('"""', '').strip()
                common_name = parts[1].strip().strip('"').strip()
                japanese_names = self._extract_names(japanese_part)
                return japanese_names, common_name
        
        # 处理单个双引号的情况
        if line.startswith('"') and '",' in line:
            # 格式："名称1, 名称2",中文名
            parts = line.split('",', 1)
            if len(parts) == 2:
                japanese_part = parts[0].strip('"').strip()
                common_name = parts[1].strip().strip('"').strip()
                japanese_names = self._extract_names(japanese_part)
                return japanese_names, common_name
        
        # 普通格式：找到最后一个逗号
        last_comma_idx = line.rfind(',')
        
        if last_comma_idx == -1:
            # 没有逗号，无效行
            return [], None
        
        # 分割为日文名部分和中文名部分
        japanese_part = line[:last_comma_idx].strip()
        common_name = line[last_comma_idx + 1:].strip()
        
        # 去掉可能的引号
        japanese_part = japanese_part.strip('"').strip()
        common_name = common_name.strip('"').strip()
        
        # 提取日文名列表
        japanese_names = self._extract_names(japanese_part)
        
        return japanese_names, common_name
    
    def _contains_multiple_names(self, text: str) -> bool:
        """
        判断文本是否包含多个名称
        
        Args:
            text: 待判断的文本
            
        Returns:
            是否包含多个名称
        """
        # 如果包含逗号或 &&，认为可能是多个名称
        return ',' in text or '&&' in text or '、' in text
    
    def _extract_names(self, text: str) -> List[str]:
        """
        从文本中提取所有有效的人名
        
        支持多种分隔符：
        - 逗号：,
        - 多个逗号：,,,
        - &&：&&
        - 中文顿号：、
        - 混合使用
        
        Args:
            text: 包含多个名称的文本
            
        Returns:
            提取出的人名列表
        """
        import re
        
        # 替换所有分隔符为统一的分隔符（使用 |）
        # 支持：逗号、&&、中文顿号、多个连续的分隔符
        text = re.sub(r'[,，、]+', '|', text)  # 逗号类分隔符
        text = re.sub(r'&&+', '|', text)       # && 分隔符
        text = re.sub(r'\|+', '|', text)       # 合并多个 |
        
        # 分割并清理
        names = []
        for name in text.split('|'):
            name = name.strip()
            
            # 过滤掉无效的名称
            if name and self._is_valid_name(name):
                names.append(name)
        
        return names
    
    def _is_valid_name(self, name: str) -> bool:
        """
        判断是否是有效的人名
        
        过滤规则：
        - 长度至少 2 个字符
        - 不能只包含标点符号
        - 不能只包含数字
        
        Args:
            name: 待判断的名称
            
        Returns:
            是否是有效的人名
        """
        if len(name) < 2:
            return False
        
        # 不能只包含标点符号
        if all(c in '.,，、&|;；:：!！?？' for c in name):
            return False
        
        # 不能只包含数字
        if name.isdigit():
            return False
        
        return True
    
    def _extract_name_variants(self, name: str) -> List[str]:
        """
        从名称中提取所有变体（处理括号）
        
        例如：
        - "ひなたなつ（日向なつ）" -> ["ひなたなつ（日向なつ）", "ひなたなつ", "日向なつ"]
        - "田中レモン" -> ["田中レモン"]
        
        Args:
            name: 原始名称
            
        Returns:
            名称变体列表（包含原始名称）
        """
        import re
        
        variants = [name]  # 始终包含原始名称
        
        # 匹配各种括号：（）、()、【】、[]
        bracket_patterns = [
            r'（([^）]+)）',  # 全角括号
            r'\(([^)]+)\)',   # 半角括号
            r'【([^】]+)】',  # 全角方括号
            r'\[([^\]]+)\]',  # 半角方括号
        ]
        
        for pattern in bracket_patterns:
            matches = re.findall(pattern, name)
            if matches:
                # 提取括号外的内容
                name_without_brackets = re.sub(pattern, '', name).strip()
                if name_without_brackets:
                    variants.append(name_without_brackets)
                
                # 提取括号内的内容
                for match in matches:
                    match = match.strip()
                    if match:
                        variants.append(match)
        
        # 去重，保持顺序
        seen = set()
        unique_variants = []
        for v in variants:
            if v and v not in seen:
                seen.add(v)
                unique_variants.append(v)
        
        if len(unique_variants) > 1:
            logger.debug(f"[ActorMapper] Extracted variants from '{name}': {unique_variants}")
        
        return unique_variants
    
    def map_actor_name(self, japanese_name: str) -> str:
        """
        映射单个演员名称（支持括号变体提取和一致性检查）
        
        处理流程：
        1. 先尝试直接映射原始名称
        2. 如果失败，提取括号内外的名称变体
        3. 检查所有变体是否映射到同一个人
        4. 如果是，返回该映射；否则返回原始名称
        
        示例：
        - "ひなたなつ（日向なつ）" -> 提取 ["ひなたなつ", "日向なつ"]
        - 如果两者都映射到 "日向夏"，则返回 "日向夏"
        - 如果映射不一致或没有映射，返回原始名称
        
        Args:
            japanese_name: 日文名
            
        Returns:
            常用名（如果找到一致的映射）或原名
        """
        # 先尝试直接映射
        if japanese_name in self.alias_map:
            mapped_name = self.alias_map[japanese_name]
            logger.debug(f"[ActorMapper] Direct mapped: {japanese_name} -> {mapped_name}")
            return mapped_name
        
        # 提取名称变体
        variants = self._extract_name_variants(japanese_name)
        
        # 如果只有一个变体（即原始名称），直接返回
        if len(variants) == 1:
            return japanese_name
        
        # 尝试映射所有变体
        mapped_variants = []
        for variant in variants[1:]:  # 跳过第一个（原始名称已经尝试过）
            if variant in self.alias_map:
                mapped_variants.append(self.alias_map[variant])
        
        # 如果没有任何变体被映射，返回原名
        if not mapped_variants:
            return japanese_name
        
        # 检查所有映射是否一致（都映射到同一个人）
        unique_mappings = set(mapped_variants)
        
        if len(unique_mappings) == 1:
            # 所有变体都映射到同一个人
            mapped_name = mapped_variants[0]
            logger.debug(f"[ActorMapper] Variant mapped (consistent): {japanese_name} -> {mapped_name} (via {len(mapped_variants)} variants)")
            return mapped_name
        else:
            # 映射不一致，返回原名
            logger.warning(f"[ActorMapper] Inconsistent mappings for '{japanese_name}': {unique_mappings}")
            return japanese_name
    
    def map_actors_list(self, actors: List[str]) -> List[str]:
        """
        映射演员列表（支持多对一映射和自动去重）
        
        Args:
            actors: 演员名称列表
            
        Returns:
            映射后的演员名称列表（已去重，保持顺序）
            
        示例：
            输入: ["田中レモン", "楓カレン", "明里つむぎ"]
            如果 CSV 中有多对一映射: 田中レモン 和 楓カレン 映射到 田中柠檬
            输出: ["田中柠檬", "明里紬"]  # 田中レモン 和 楓カレン 合并为 田中柠檬
        """
        if not actors:
            return []
        
        # 映射所有演员名称
        mapped_actors = [self.map_actor_name(actor) for actor in actors]
        
        # 去重，保持顺序
        seen: Set[str] = set()
        unique_mapped_actors = []
        
        for actor in mapped_actors:
            if actor not in seen:
                seen.add(actor)
                unique_mapped_actors.append(actor)
        
        # 统计映射和合并情况
        mapped_count = sum(1 for orig, mapped in zip(actors, mapped_actors) if orig != mapped)
        merged_count = len(mapped_actors) - len(unique_mapped_actors)
        
        if mapped_count > 0:
            logger.info(f"[ActorMapper] Mapped {mapped_count}/{len(actors)} actor names")
        if merged_count > 0:
            logger.info(f"[ActorMapper] Merged {merged_count} duplicate mappings")
        
        return unique_mapped_actors
    
    def select_longest_actors(self, metadata: Dict[str, Any]) -> Optional[List[str]]:
        """
        从元数据中选择最长的非空 actors 字段
        
        Args:
            metadata: 完整的元数据字典
            
        Returns:
            最长的 actors 列表，或 None
        """
        all_actors_lists = []
        
        def extract_recursive(obj, path=""):
            """递归提取所有 actors 字段"""
            if isinstance(obj, dict):
                for key, value in obj.items():
                    if key == "actors":
                        if isinstance(value, list) and value:
                            all_actors_lists.append((len(value), value, path))
                            logger.debug(f"[ActorMapper] Found actors at {path}.{key}: {len(value)} actors")
                        elif isinstance(value, str) and value.strip():
                            all_actors_lists.append((1, [value.strip()], path))
                            logger.debug(f"[ActorMapper] Found actors at {path}.{key}: 1 actor (string)")
                    else:
                        extract_recursive(value, f"{path}.{key}")
            elif isinstance(obj, list):
                for i, item in enumerate(obj):
                    extract_recursive(item, f"{path}[{i}]")
        
        extract_recursive(metadata)
        
        if not all_actors_lists:
            logger.warning("[ActorMapper] No actors field found in metadata")
            return None
        
        # 选择最长的
        longest = max(all_actors_lists, key=lambda x: x[0])
        length, actors, path = longest
        
        logger.info(f"[ActorMapper] Selected longest actors list: {length} actors from {path}")
        
        return actors
    
    def process_metadata(self, metadata: Dict[str, Any]) -> Dict[str, Any]:
        """
        处理元数据，选择最长的 actors 并映射为常用名
        
        Args:
            metadata: 原始元数据
            
        Returns:
            更新了 actors 字段的元数据
        """
        # 选择最长的 actors
        actors = self.select_longest_actors(metadata)
        
        if not actors:
            logger.warning("[ActorMapper] No actors to map")
            metadata['actors'] = None
            return metadata
        
        # 映射为常用名
        mapped_actors = self.map_actors_list(actors)
        
        # 更新元数据
        metadata['actors'] = mapped_actors
        metadata['actors_original'] = actors  # 保留原始名称供参考
        
        return metadata


# 全局实例
actor_mapper = ActorMapper()


def map_actors_in_metadata(metadata: Dict[str, Any]) -> Dict[str, Any]:
    """
    便捷函数：为元数据映射演员名称
    
    Args:
        metadata: 原始元数据
        
    Returns:
        更新了 actors 字段的元数据
    """
    return actor_mapper.process_metadata(metadata)


__all__ = [
    'ActorMapper',
    'actor_mapper',
    'map_actors_in_metadata',
]
