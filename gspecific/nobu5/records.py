"""Fixed castle record layout used by both extraction and translation repair."""

from gspecific.nobu5pk.extract_nb5_name_scripts import try_read_sn_region_field

SN_REGION_START = 0x50F4
SN_REGION_COUNT = 173
SN_REGION_STRIDE = 0x26
SN_REGION_END = SN_REGION_START + SN_REGION_COUNT * SN_REGION_STRIDE


def extract_region_records(data):
    result = {}
    for index in range(SN_REGION_COUNT):
        record_start = SN_REGION_START + index * SN_REGION_STRIDE
        record = data[record_start : record_start + SN_REGION_STRIDE]
        field = record[6:14]
        value = try_read_sn_region_field(record, 6, 8)
        if value is None:
            raise ValueError(f"Invalid regional name record {index}")
        raw, name = value
        if any(field[len(raw) :]):
            raise ValueError(f"Nonzero regional-name padding at record {index}")
        start = record_start + 6
        result[f"{start:05X}={start + len(raw) - 1:05X}"] = name
    return result
