import json
import unittest

from invoice_tool.service_reports.translation import translate_chiller_report_texts


class ChillerReportTranslationTest(unittest.TestCase):
    def test_chinese_fields_are_translated_and_english_fields_are_preserved(self):
        calls = []

        def fake_chat(messages, config, *, include_tools, max_tokens):
            calls.append((messages, include_tools, max_tokens))
            source = json.loads(messages[1]["content"])["reports"]
            translated = []
            for report in source:
                translated.append({
                    "fault": "Compressor alarm" if report["fault"] else "",
                    "analysis": "Inspected wiring" if report["analysis"] else "",
                    "steps": "1. Replaced relay" if report["steps"] else "",
                    "result": "Unit running normally" if report["result"] else "",
                })
            return {"content": json.dumps({"reports": translated})}

        output = translate_chiller_report_texts(
            [{"fault": "压缩机报警", "analysis": "检查线路", "steps": "1. 更换继电器", "result": "机组运行正常"}],
            call_chat=fake_chat, settings=lambda: {"api_key": "test", "model": "test"},
        )
        self.assertEqual(output[0]["fault"], "Compressor alarm")
        self.assertEqual(output[0]["steps"], "1. Replaced relay")
        self.assertEqual(calls[0][1], False)

    def test_english_only_reports_do_not_call_translation_service(self):
        output = translate_chiller_report_texts(
            [{"fault": "Pressure alarm", "analysis": "", "steps": "", "result": "OK"}],
            call_chat=lambda *args, **kwargs: self.fail("English-only reports should not call the translator"),
            settings=lambda: {},
        )
        self.assertEqual(output[0]["fault"], "Pressure alarm")

    def test_large_batches_are_split_into_bounded_calls(self):
        calls = []

        def fake_chat(messages, config, **kwargs):
            source = json.loads(messages[1]["content"])["reports"]
            calls.append(len(source))
            return {"content": json.dumps({"reports": [
                {"fault": "Failure", "analysis": "", "steps": "", "result": ""} for _ in source
            ]})}

        reports = [{"fault": "故障"} for _ in range(9)]
        output = translate_chiller_report_texts(
            reports, call_chat=fake_chat, settings=lambda: {"api_key": "test", "model": "test"},
        )
        self.assertEqual(len(output), 9)
        self.assertEqual(calls, [8, 1])


if __name__ == "__main__":
    unittest.main()
