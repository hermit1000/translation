import json
import re
from pathlib import Path
from rich.console import Console
from module.content import Content
from module.font_table import get_cached_font_table


AUTO_FILL_REMAINING = False
FILL_CHARACTER = "␀"  # "_" or "␀"
line_check = -1  # Debug output width; -1 disables line wrapping.


def expand_missing_custom_words(dialogue: str, custom_words: dict) -> str:
    def replace_token(match):
        word = match.group(1)
        if word in custom_words:
            return match.group(0)

        parts = [f"|{character}" for character in word]
        missing = [part for part in parts if part not in custom_words]
        if word.startswith("|") or missing:
            missing_tokens = [word] if word.startswith("|") else missing
            raise ValueError(
                f"Custom word '{match.group(0)}' cannot be expanded: "
                f"{', '.join('{' + token + '}' for token in missing_tokens)} "
                "not found in custom_word.json."
            )
        return "".join("{" + part + "}" for part in parts)

    return re.sub(r"\{([^{}]+)\}", replace_token, dialogue)


def format_debug_dialogue(dialogue: str, font_table, custom_words: dict) -> str:
    if line_check == -1:
        return dialogue
    if line_check <= 0:
        raise ValueError("line_check must be -1 or a positive integer")

    lines = []
    current_line = []
    current_length = 0
    index = 0
    while index < len(dialogue):
        if dialogue.startswith("|␂", index):
            lines.append("".join(current_line))
            current_line = []
            current_length = 0
            index += 2
            continue

        if dialogue[index] == "{" and "}" in dialogue[index:]:
            end = dialogue.index("}", index) + 1
            token = dialogue[index:end]
        elif dialogue[index] == "|" and index + 1 < len(dialogue):
            token = dialogue[index : index + 2]
        else:
            token = dialogue[index]

        token_length = font_table.check_length_from_sentence(token, custom_words=custom_words)
        if current_line and current_length + token_length > line_check:
            lines.append("".join(current_line))
            current_line = []
            current_length = 0

        current_line.append(token)
        current_length += token_length
        index += len(token)

    if current_line or not lines:
        lines.append("".join(current_line))
    return "\n".join(lines)


def fill_remaining_space(dialogue: str, remaining_length: int, fill_character: str) -> str:
    if remaining_length <= 0:
        return dialogue
    if fill_character not in {"_", "␀"}:
        raise ValueError(f"Unsupported fill character: {fill_character}")

    dialogue += fill_character * (remaining_length // 2)
    if remaining_length % 2:
        dialogue += f"|{fill_character}"
    return dialogue


def main():
    ws_num = 5
    platform = "dos"
    platform = "pc98"
    base_dir = Path(f"c:/work_han/workspace{ws_num}")
    base_script_dir = base_dir / f"script-{platform}"
    script_path = base_script_dir / "MAIN.EXE_kor.json"
    script_path = base_script_dir / "BFILE.NB5_kor.json"
    # script_path = base_script_dir / "BGSET.EXE_kor.json"
    # script_path = base_script_dir / "MES.CIM_kor.json"
    # script_path = base_script_dir / "MFMAIN.EXE_kor.json"
    custom_word_path = base_script_dir / "custom_word.json"
    custom_words = {}
    if custom_word_path.exists():
        with open(custom_word_path, "r", encoding="utf-8") as f:
            custom_words = json.load(f)

    dst_font_table = get_cached_font_table(
        file_path=Path("./font_table/font_table-kor-jin.json"),
        base_dir=base_dir,
        custom_char_path=base_script_dir / "custom_char.json",
    )

    # … ␀ ␁
    dialogue_array = {
        "14804=14896": "周防大内氏家臣。長門守護代。陶晴賢の|␂謀反の際にはこれに従ったが、積極的に|␂は動かず、孫の隆世が陶氏に従い、家中|␂が分裂したという。文人としても著名。",
        "148A8=14934": "越後上杉氏家臣。父・高広と共に上野厩|␂橋城にあって、謙信の関東経略に尽力。|␂「御館の乱」の際は景虎側の中心人物と|␂して活躍した。のち暗殺される。",
        "1494C=149C4": "肝付氏庶流。父・兼演に続いて大隅加治|␂木領主を務めた。後に島津貴久・義久の|␂家老となり、伊東氏攻めなどに軍功を立|␂てている。",
        "149F0=14A76": "肥後相良氏家臣。犬童頼安と共に相良氏|␂を支えた忠臣。特に渉外の才に優れ、島|␂津氏や豊臣氏との交渉に使者として立ち|␂相良氏存続を全うさせた。",
        "14A94=14B20": "山内上杉氏重臣。北条氏康の武蔵侵攻軍|␂に下る。氏康の三男・氏邦が泰邦の娘と|␂結婚して藤田氏を継ぐと、自身は用土城|␂に入って「用土」氏を名乗った。",
        "14B38=14BAE": "信濃佐久郡の土豪で、村上氏麾下。楽巌|␂寺雅方らと共に武田信玄の侵攻に抵抗し|␂たが、村上氏敗北後は、武田氏の配下と|␂なった。",
        "14BDC=14C56": "奥州伊達氏家臣。政宗に重用され、領内|␂の内乱や謀反の鎮圧に腕を振るう。その|␂冷酷非情な采配は「闇の仕置人」の異名|␂をとらせた。",
    }

    # "14804=14896": "스오 오우치씨 가신. 나가토 슈고다이. 스에 하루카타의|␂모반 때 이에 따랐으나 적극적으로|␂움직이지 않았고 손자 다카요가 스에씨를 따라 가문|␂이 분열되었다고 한다. 문인으로도 유명하다.",
    # "148A8=14934": "에치고 우에스기씨 가신. 아버지 다카히로와 함께 고즈케 우마야|␂바시성에 있으면서 겐신의 간토 경략에 힘썼다.|␂「오타테의 난」 때에는 가게토라 측의 중심인물로|␂활약했다. 뒤에 암살되었다.",
    # "1494C=149C4": "기모쓰키씨 서류. 아버지 가네히로에 이어 오스미 가지|␂키 영주를 맡았다. 뒤에 시마즈 다카히사·요시히사의|␂가로가 되어 이토씨 공략 등에서 군공을 세|␂웠다.",
    # "149F0=14A76": "히고 사가라씨 가신. 인도 요리야스와 함께 사가라씨|␂를 지탱한 충신. 특히 외교 재능이 뛰어나 시마|␂즈씨와 도요토미씨와의 교섭에서 사자로 나서|␂사가라씨의 존속을 지켜냈다.",
    # "14A94=14B20": "야마노우치 우에스기씨 중신. 호조 우지야스의 무사시 침공군|␂에 항복했다. 우지야스의 셋째 아들 우지쿠니가 야스쿠니의 딸과|␂혼인해 후지타씨를 잇자 자신은 요도성|␂에 들어가 「요도」씨를 칭했다.",
    # "14B38=14BAE": "시나노 사쿠군의 토호로 무라카미씨 휘하. 가쿠간|␂지 마사카타 등과 함께 다케다 신겐의 침공에 저항했|␂으나 무라카미씨 패배 후에는 다케다씨의 휘하가|␂되었다.",
    # "14BDC=14C56": "오슈 다테씨 가신. 마사무네에게 중용되어 영내|␂의 내란과 모반 진압에 수완을 발휘했다. 그|␂냉혹비정한 지휘는 「어둠의 처단자」라는 이명|␂을 얻게 했다.",

    console = Console()
    confirmed = False
    confirmed = True
    for script_range, dialogue in dialogue_array.items():
        dialogue = expand_missing_custom_words(dialogue, custom_words)
        dialogue = dialogue.replace(" ", "|_")
        # dialogue = dialogue.replace(" ", "_")

        dialogue_array[script_range] = dialogue
        length = dst_font_table.check_length_from_address(script_range)
        length_from_dialogue = dst_font_table.check_length_from_sentence(sentence=dialogue, custom_words=custom_words)
        if AUTO_FILL_REMAINING and length_from_dialogue < length:
            dialogue = fill_remaining_space(dialogue, length - length_from_dialogue, FILL_CHARACTER)
            dialogue_array[script_range] = dialogue
            length_from_dialogue = dst_font_table.check_length_from_sentence(
                sentence=dialogue,
                custom_words=custom_words,
            )

        if length != length_from_dialogue:
            confirmed = False
            console.print(
                f"{length} {format_debug_dialogue(dialogue, dst_font_table, custom_words)} {length_from_dialogue - length}",
                style="yellow",
            )
        else:
            print(
                length,
                format_debug_dialogue(dialogue, dst_font_table, custom_words),
                length_from_dialogue - length,
            )

    if confirmed:
        if not script_path.exists():
            print(f"Script file {script_path} does not exist.")
            return
        with open(script_path, "r", encoding="utf-8") as f:
            src_script = json.load(f)

        for script_range, dialogue in dialogue_array.items():
            if script_range in src_script:
                content = Content.parse(src_script[script_range])
                content.text = dialogue
            else:
                content = Content(text=dialogue)
            src_script[script_range] = content.serialize()

        console.print("Saved", style="green")
        with open(script_path, "w", encoding="utf-8", newline="\r\n") as f:
            json.dump(src_script, f, ensure_ascii=False, indent=4)


if __name__ == "__main__":
    main()
