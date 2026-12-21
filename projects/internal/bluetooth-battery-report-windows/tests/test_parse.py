from btbattery.model import AepInfo, DevNode
from btbattery.parse import (
    address_from_instance_id,
    format_address,
    merge_readings,
    normalize_aep_address,
    valid_battery,
)

BTHLE = "BTHLE\\Dev_e99a984fde0b\\a&1745455e&0&e99a984fde0b"
BTHENUM_DEV = "BTHENUM\\DEV_F05CD5394AE3\\A&8FFBF6&0&BLUETOOTHDEVICE_F05CD5394AE3"
BTHENUM_SVC = (
    "BTHENUM\\{0000111E-0000-1000-8000-00805F9B34FB}_VID&0001004C_PID&200E"
    "\\A&8FFBF6&0&F05CD5394AE3_C00000000"
)
XBOX_1 = "BTHLE\\Dev_f46ad7328a72\\a&1745455e&0&f46ad7328a72"
XBOX_2 = "BTHLE\\Dev_f46ad7328a72\\a&bbc5cff&0&f46ad7328a72"


# --- AC6 ------------------------------------------------------------------------------------


def test_ac6_bthle_address():
    assert address_from_instance_id(BTHLE) == "e99a984fde0b"


def test_ac6_bthenum_device_address():
    assert address_from_instance_id(BTHENUM_DEV) == "f05cd5394ae3"


def test_ac6_bthenum_service_address():
    assert address_from_instance_id(BTHENUM_SVC) == "f05cd5394ae3"


def test_ac6_non_matching_id():
    assert address_from_instance_id("USB\\VID_303A&PID_1001\\28:84:85:78:56:E4") is None
    assert address_from_instance_id("") is None


def test_ac6_case_insensitive():
    for iid in (BTHLE, BTHENUM_DEV, BTHENUM_SVC):
        assert address_from_instance_id(iid.lower()) == address_from_instance_id(iid)
        assert address_from_instance_id(iid.upper()) == address_from_instance_id(iid)
    assert address_from_instance_id(BTHENUM_SVC.lower()) == "f05cd5394ae3"


def test_normalize_aep_address():
    assert normalize_aep_address("d0:49:16:56:CD:69") == "d0491656cd69"
    assert normalize_aep_address("192.168.1.71") is None
    assert normalize_aep_address(None) is None
    assert normalize_aep_address("d0:49:16:56:cd") is None


def test_valid_battery():
    assert valid_battery(0) == 0 and valid_battery(100) == 100
    assert valid_battery(101) is None and valid_battery(255) is None
    assert valid_battery(-1) is None and valid_battery(None) is None
    assert valid_battery(True) is None and valid_battery(50.0) is None


# --- AC7 ------------------------------------------------------------------------------------


def test_ac7_xbox_two_devnodes():
    nodes = [
        DevNode(XBOX_1, "Xbox Wireless Controller", pnp=100),
        DevNode(XBOX_2, "Xbox Wireless Controller", pnp=100),
    ]
    out = merge_readings(nodes)
    assert len(out) == 1
    r = out[0]
    assert (r.address, r.battery, r.source, r.name) == (
        "f46ad7328a72", 100, "pnp", "Xbox Wireless Controller")
    assert r.connected is False


def test_ac7_pnp_preferred_and_minimum():
    nodes = [
        DevNode(BTHENUM_DEV, "AirPods", pnp=40),
        DevNode(BTHENUM_SVC, "AirPods HF", pnp=55),
        DevNode(BTHENUM_SVC.replace("8FFBF6", "192923A0"), "AirPods", pnp_alt=90),
    ]
    (r,) = merge_readings(nodes)
    assert (r.battery, r.source) == (40, "pnp")


def test_ac7_alt_only():
    (r,) = merge_readings([DevNode(BTHLE, "Keys", pnp_alt=70)])
    assert (r.battery, r.source) == (70, "pnp_alt")


def test_ac7_invalid_values_ignored():
    nodes = [
        DevNode(XBOX_1, "Pad", pnp=101),
        DevNode(XBOX_2, "Pad", pnp=None),
    ]
    assert merge_readings(nodes) == []
    nodes.append(DevNode(XBOX_2 + "x", "Pad", pnp=None))  # no address -> dropped
    assert merge_readings(nodes) == []
    (r,) = merge_readings([DevNode(XBOX_1, "Pad", pnp=101, pnp_alt=30)])
    assert (r.battery, r.source) == (30, "pnp_alt")


def test_ac7_name_fallback_to_formatted_address():
    (r,) = merge_readings([DevNode(BTHLE, "", pnp=12)])
    assert r.name == "E9:9A:98:4F:DE:0B" == format_address("e99a984fde0b")


def test_ac7_name_fallback_to_aep_name_and_order():
    (r,) = merge_readings([DevNode(BTHLE, "  ", pnp=12)],
                          {"e99a984fde0b": AepInfo("e99a984fde0b", "Keys AEP", None)})
    assert r.name == "Keys AEP"
    nodes = [DevNode(XBOX_2, "Second", pnp=1), DevNode(XBOX_1, "First", pnp=2)]
    assert merge_readings(nodes)[0].name == "First"  # sorted by instance id


def test_connected_from_aep_and_devnode_fallback():
    aeps = {"e99a984fde0b": AepInfo("e99a984fde0b", "", True)}
    assert merge_readings([DevNode(BTHLE, "K", pnp=5)], aeps)[0].connected is True
    # AEP answered False: AEP wins over the devnode flag
    aeps = {"e99a984fde0b": AepInfo("e99a984fde0b", "", False)}
    assert merge_readings([DevNode(BTHLE, "K", pnp=5, connected=True)], aeps)[0].connected is False
    # No AEP answer (timeout or None): devnode flag, else False
    assert merge_readings([DevNode(BTHLE, "K", pnp=5, connected=True)])[0].connected is True
    none_aep = {"e99a984fde0b": AepInfo("e99a984fde0b", "", None)}
    assert merge_readings([DevNode(BTHLE, "K", pnp=5)], none_aep)[0].connected is False


def test_merge_sorted_by_address():
    nodes = [DevNode(XBOX_1, "X", pnp=1), DevNode(BTHLE, "K", pnp=2)]
    assert [r.address for r in merge_readings(nodes)] == ["e99a984fde0b", "f46ad7328a72"]
