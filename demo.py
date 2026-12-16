"""Offline evidence check using synthetic speech and simulated sentence labels."""
from minutes_core import validated_facts, render_minutes

SOURCE = "小陈：我负责整理测试报告，周五前完成。\n小林：是否需要增加导出功能？\n小陈：预算下周再讨论。"
LABELS = [{"kind": "action", "ids": [1]}, {"kind": "decision", "ids": [2]}]

if __name__ == "__main__":
    facts, warnings = validated_facts(SOURCE, LABELS)
    print(render_minutes(facts))
    for warning in warnings:
        print(warning)
