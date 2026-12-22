import requests

sample_features = {'SrcPort': 49739, 'DstPort': 5228, 'Protocol': 6, 'FlowDuration': 1864253, 'TotFwdPkts': 2, 'TotBwdPkts': 4, 'TotLenFwdPkts': 0, 'TotLenBwdPkts': 1140, 'FwdPktLenMax': 0, 'FwdPktLenMin': 0, 'FwdPktLenMean': 0.0, 'FwdPktLenStd': 0.0, 'BwdPktLenMax': 285, 'BwdPktLenMin': 285, 'BwdPktLenMean': 285.0, 'BwdPktLenStd': 0.0, 'FlowByts/s': 611.5049835, 'FlowPkts/s': 3.218447282, 'FlowIATMean': 372850.6, 'FlowIATStd': 271733.1417, 'FlowIATMax': 765999, 'FlowIATMin': 118, 'FwdIATTot': 118, 'FwdIATMean': 118.0, 'FwdIATStd': 0.0, 'FwdIATMax': 118, 'FwdIATMin': 118, 'BwdIATTot': 1531966, 'BwdIATMean': 510655.3333, 'BwdIATStd': 221134.104, 'BwdIATMax': 765999, 'BwdIATMin': 382954, 'FwdPSHFlags': 0, 'BwdPSHFlags': 1, 'FwdURGFlags': 0, 'BwdURGFlags': 0, 'FwdHeaderLen': 76, 'BwdHeaderLen': 128, 'FwdPkts/s': 1.072815761, 'BwdPkts/s': 2.145631521, 'PktLenMin': 0, 'PktLenMax': 285, 'PktLenMean': 203.5714286, 'PktLenStd': 139.0657604, 'PktLenVar': 19339.28571, 'FINFlagCnt': 0, 'SYNFlagCnt': 0, 'RSTFlagCnt': 0, 'PSHFlagCnt': 1, 'ACKFlagCnt': 1, 'URGFlagCnt': 0, 'CWEFlagCount': 0, 'ECEFlagCnt': 0, 'Down/UpRatio': 2, 'PktSizeAvg': 237.5, 'FwdSegSizeAvg': 0.0, 'BwdSegSizeAvg': 285.0, 'FwdByts/bAvg': 0, 'FwdPkts/bAvg': 0, 'FwdBlkRateAvg': 0, 'BwdByts/bAvg': 0, 'BwdPkts/bAvg': 0, 'BwdBlkRateAvg': 0, 'SubflowFwdPkts': 2, 'SubflowFwdByts': 0, 'SubflowBwdPkts': 4, 'SubflowBwdByts': 1140, 'InitFwdWinByts': -1, 'InitBwdWinByts': 357, 'FwdActDataPkts': 0, 'FwdSegSizeMin': 0, 'ActiveMean': 0.0, 'ActiveStd': 0.0, 'ActiveMax': 0, 'ActiveMin': 0, 'IdleMean': 0.0, 'IdleStd': 0.0, 'IdleMax': 0, 'IdleMin': 0}

response = requests.post(
    "http://127.0.0.1:5000/api/classify",
    json={"features": sample_features}
)

print("Status code:", response.status_code)
print("Response:", response.json())

