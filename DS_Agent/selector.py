import json
import os
import re
from config import MAX_FILES

def select_files(user_prompt):
    """
    Selects relevant files based on the user prompt.
    Prioritizes directory paths mentioned in the prompt.
    If no directory is mentioned, falls back to keyword scoring.
    """
    with open("memory.json", "r", encoding="utf-8") as f:
        all_files = json.load(f)

    # Normalize all paths in the memory for consistent matching
    # and create a quick lookup map from normalized lowercased path to original path
    path_map = {os.path.normpath(f["path"].lower()): f["path"] for f in all_files}
    
    # 1. Try to find directory/file paths in the prompt
    potential_paths = re.findall(r'[\w/\\.-]+', user_prompt)
    
    selected_files = set()

    for path in potential_paths:
        # Normalize the path from the prompt for matching
        norm_path = os.path.normpath(path).lower()
        
        # A. Check for a direct file match
        if norm_path in path_map:
            selected_files.add(path_map[norm_path])
            continue

        # B. Check if it's a directory by seeing if any indexed files start with it
        # We add a path separator to ensure we match a directory, not a file prefix
        dir_path_prefix = os.path.join(norm_path, '')
        
        for indexed_path_lower, original_path in path_map.items():
            if indexed_path_lower.startswith(dir_path_prefix):
                selected_files.add(original_path)
    
    # If we found files by matching a directory or specific files, return them
    if selected_files:
        return sorted(list(selected_files))[:MAX_FILES]

    # 2. If no path was matched, fall back to the original keyword scoring
    keywords = user_prompt.lower().split()
    scored = []

    for f in all_files:
        path_lower = os.path.normpath(f["path"]).lower()
        score = sum(k in path_lower for k in keywords)
        if score > 0:
            scored.append((score, f["path"]))

    scored.sort(key=lambda x: x[0], reverse=True)
    
    return [p for _, p in scored[:MAX_FILES]]
