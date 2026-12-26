using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using Newtonsoft.Json;

namespace HPNetSDKDemo
{

    enum DataType
    {
        NET_DVR_SYSHEAD = 1,
        NET_DVR_STREAMDATA = 2,
        NET_DVR_RECV_END = 3
    };

    enum MessageType
    {
        INS_PLAY_EXCEPTION = 0,   
        INS_PLAY_RECONNECT = 1,  
        INS_PLAY_RECONNECT_EXCEPTION = 2, 
        INS_PLAY_START = 3, 
        INS_PLAY_STOP = 4, 
        INS_PLAY_ARCHIVE_END = 5,
        INS_DOWNLOAD_START = 13, 
        INS_DOWNLOAD_STOP = 14, 
        INS_DOWNLOAD_EXCEPTION = 15, 
        INS_VOICETALK_START = 16,
        INS_VOICETALK_STOP = 17, 
        INS_VOICETALK_EXCEPTION = 18, 
        INS_PTZ_EXCEPTION = 19,
        INS_RECORD_FILE = 20, 
        INS_RECORD_SEARCH_END = 21, 
        INS_RECORD_SEARCH_FAILED = 22, 
        INS_DEFENSE_SUCCESS = 23, 
        INS_DEFENSE_FAILED = 24, 
        INS_PLAY_ARCHIVE_EXCEPTION = 28, 
        INS_PTZCTRL_SUCCESS = 46, 
        INS_PTZCTRL_FAILED = 47, 
        INS_USER_STOP_DOWNLOAD = 108 
    };

    public class PlaybackTime
    {
        public string startTime { get; set; }
        public string endTime { get; set; }
    }

    public class DeviceInfo
    {
        public string deviceName { get; set; }
        public string deviceSerial { get; set; }
        public string deviceType { get; set; }
        public string deviceVersion { get; set; }
        public int mainCategory { get; set; }
        public int subCategory { get; set; }
        public int deviceOnlineStatus { get; set; }
        public int isSubscribed { get; set; }
        public string deviceAddTime { get; set; }
    }

    public class DeviceData
    {
        public int totalNum { get; set; }
        public int matchNum { get; set; }
        public List<DeviceInfo> list { get; set; }
    }

    public class DeviceRootObject
    {
        public string errorCode { get; set; }
        public string message { get; set; }
        public DeviceData data { get; set; }
    }

    public class DeviceCamera
    {
        public string deviceSerial { get; set; }
        public string ipcSerial { get; set; }
        public int channelNo { get; set; }
        public string deviceName { get; set; }
        public string channelName { get; set; }
        public int status { get; set; }
        public string isShared { get; set; }
        public string picUrl { get; set; }
        public int isEncrypt { get; set; }
        public int videoLevel { get; set; }
        public bool relatedIpc { get; set; }
    }

    public class DeviceCameraRootObject
    {
        public List<DeviceCamera> data { get; set; }
        public string code { get; set; }
        public string msg { get; set; }
    }

    public class DeviceRemoveReqList
    {
        public string deviceSerial { get; set; }
    }

    public class DeviceRemoveReqRootObject
    {
        public List<DeviceRemoveReqList> deviceList { get; set; }
    }

    public class DeviceRemoveRspData
    {
        public string deviceSerial { get; set; }
        public int subErrorCode { get; set; }
    }

    public class DeviceRemoveRspRootObject
    {
        public string errorCode { get; set; }
        public string message { get; set; }
    }


    public class SubscribeRetRootObject
    {
        public string errorCode { get; set; }
        public string message { get; set; }
    }

    public class EventData
    {
        public string deviceSerial { get; set; }
        public string dateTime { get; set; }
        public string triggerTime { get; set; }
        public string eventType { get; set; }
        public string eventDescription { get; set; }
    }

    public class EventDataDetail
    {
        public string deviceSerial;
        public string dateTime;
        public string triggerTime;
        public string eventType;
        public string eventDescription;
        public string dataDetail = string.Empty;
    }


    public class SearchFileListItem
    {
        public int Crypt { get; set; }
        public string EndTime { get; set; }
        public int FileSource { get; set; }
        public string KeyCheckSum { get; set; }
        public string ServerIP { get; set; }
        public string StartTime { get; set; }
        public int StorageVersion { get; set; }
        public int VideoType { get; set; }
    }

    public class SearchFileRoot
    {
        public List<SearchFileListItem> FileList { get; set; }
        public int FileSize { get; set; }
    }
}
