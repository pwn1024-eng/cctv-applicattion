using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Runtime.InteropServices;

namespace HPNetSDKDemo
{
    enum HPNet_LOCAL_CFG_TYPE
    {
        HPNet_LOCAL_CFG_TYPE_PLATFORM_ADDR = 0,
        HPNet_LOCAL_CFG_TYPE_ARC_AUTH = 1,
        HPNet_LOCAL_CFG_TYPE_STREAM_MODE = 2,
        HPNet_LOCAL_CFG_TYPE_LOG = 3,
        HPNet_LOCAL_CFG_TYPE_AK_AUTH = 4
    }

    enum PICTURE_TYPE
    {
        HPNet_BMP = 0,
        HPNet_JPEG = 1
    };

    struct HPNet_PLATFORM_ADDR
    {
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 1024)]
        public String szAddr;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 1024)]
        public String szRes;
    };

    struct HPNet_ARC_AUTH
    {
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 65)]
        public String szARCID;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 65)]
        public String szARCKey;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 512)]
        public String szRes;
    }

    struct HPNet_AK_AUTH
    {
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 65)]
        public String szAK;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 65)]
        public String szSK;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 512)]
        public String szRes;
    }

    struct HPNET_RECT
    {
        public int left;
        public int top;
        public int right;
        public int bottom;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)]
        public String szRes;
    }

    struct HPNet_LOG_CONFIG
    {
        public int iLevel;//0-Close，1-DEBUG，2-WARN(default)，3-ERROR。。
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)]
        public String szPath;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)]
        public String szRes;
    };

    public delegate void PreviewCallBack(int iRealPlayHandle, int iType, int iSubType, IntPtr pData, int iLen, IntPtr pUser);
    public delegate void PlayBackCallBack(int iPlayBackHandle, int iType, int iSubType, IntPtr pData, int iLen, IntPtr pUser);
    public delegate void DownloadCallBack(int iDownloadHandle, int iType, int iSubType, IntPtr pData, int iLen, IntPtr pUser);
    public delegate void SearchFileCallBack(int iSearchHandle, int iType, IntPtr pData, int iLen, IntPtr pUser);
    public delegate void VoiceTalkMsgCallBack(int iVoiceTalkHandle, int iSubType, IntPtr pUser);
    public delegate void VoiceTalkStreamTransportCallBack(int iVoiceTalkHandle, int iType, int iSubType, IntPtr pData, int iLen, IntPtr pUser);

    struct HPNet_PREVIEW_PARAM
    {
        public IntPtr hPlayWnd;
        public int iStreamType;     // Stream type, 0-Main Stream,1-Sub-Stream
        public PreviewCallBack pDataCallBack;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 64)]
        public String szSafeKey;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)]
        public String szRes;
    };

    struct HPNet_PLAYBACK_PARAM
    {
        public IntPtr hPlayWnd;
        public int iChannelNo;
        public PlayBackCallBack pDataCallBack;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 24)]
        public String szStartTime;// yyyy-MM-dd hh:mm:ss
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 24)]
        public String szStopTime;// yyyy-MM-dd hh:mm:ss
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 64)]
        public String szSafeKey;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)]
        public String szRes;
    };

    struct HPNet_DOWNLOAD_PARAM
    {
        public int iChannelNo;
        public DownloadCallBack pDataCallBack;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 24)]
        public String szStartTime;// yyyy-MM-dd hh:mm:ss
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 24)]
        public String szStopTime;// yyyy-MM-dd hh:mm:ss
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 64)]
        public String szSafeKey;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)]
        public String szSaveFile;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)]
        public String szRes;
    };

    struct HPNet_SEARCH_PARAM
    {
        public int iChannelNo;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 24)]
        public String szStartTime;// yyyy-MM-dd hh:mm:ss
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 24)]
        public String szStopTime;// yyyy-MM-dd hh:mm:ss
        public int iRecordType;
        public SearchFileCallBack pCallBack;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)]
        public String szRes;
    };

    struct HPNet_VOICETALK_PARAM
    {
        public int iChannelNo;
        public VoiceTalkMsgCallBack pCallBack;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)]
        public String szRes;
    };

    struct HPNet_VOICETALK_STREAMTRANS_PARAM
    {
        public int iChannelNo;
        public VoiceTalkStreamTransportCallBack pCallBack;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)]
        public String szRes;
    };

    struct HPNET_PLAY_SYSTEM_TIME
    {
        public ulong dwYear;
        public ulong dwMon;
        public ulong dwDay;
        public ulong dwHour;
        public ulong dwMin;
        public ulong dwSec;
        public ulong dwMs;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)]
        public String szRes;
    };

    class HPNetSDK
    {
        // 1.initialize
        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_Init(string szARCID, string szARCKey);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_Fini();

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_SetLocalConfig(HPNet_LOCAL_CFG_TYPE enumType, IntPtr pInBuf);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_GetLocalConfig(out IntPtr pOutBuf, HPNet_LOCAL_CFG_TYPE enumType);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern int HPNet_GetLastError();

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern void HPNet_FreeBuf(IntPtr pInBuf);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern void HPNet_GetSDKVersion([MarshalAs(UnmanagedType.LPArray, SizeConst = 32)] byte[] szSDKVersion);

        // 3.Stream
        // preview
        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern int HPNet_StartRealPlay(string szDevSerial, int iChannelNo, ref HPNet_PREVIEW_PARAM pPreviewParam, IntPtr pUser);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_StopRealPlay(int iRealPlayHandle);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_OpenPlaySound(int iRealPlayHandle);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_ClosePlaySound(int iRealPlayHandle);

        // playback
        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern int HPNet_StartPlayBack(string szDevSerial, ref HPNet_PLAYBACK_PARAM pPlayBackParam, IntPtr pUser);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_StopPlayBack(int iPlayBackHandle);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_PlayBackPause(int iPlayBackHandle);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_PlayBackResume(int iPlayBackHandle);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_SetPlayBackScale(int iPlayBackHandle, int iScale);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_OpenPlayBackSound(int iPlayBackHandle);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_ClosePlayBackSound(int iPlayBackHandle);

        // video download
        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern int HPNet_StartDownloadFile(string szDevSerial, ref HPNet_DOWNLOAD_PARAM pDownloadParam, IntPtr pUser);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_StopDownloadFile(int iDownloadHandle);

        // video search
        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern int HPNet_StartSearchFile(string szDevSerial, ref HPNet_SEARCH_PARAM pSearchParam, IntPtr pUser);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_StopSearchFile(int iSearchHandle);

        // 6.Voice Talk
        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern int HPNet_StartVoiceTalk(string szDeviceSerial, ref HPNet_VOICETALK_PARAM pVoiceTalkParam, IntPtr pUser);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_StopVoiceTalk(int iVoiceTalkHandle);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern int HPNet_StartVoiceTalkStreamTransport(string szDeviceSerial, ref HPNet_VOICETALK_STREAMTRANS_PARAM pVoiceTalkParam, IntPtr pUser, ref int pStreamDataType);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_StopVoiceTalkStreamTransport(int iVoiceTalkHandle);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_SendVoiceTalkStreamData(int iVoiceTalkHandle, byte[] pDataBuf, int iDataSize);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_RealPlayManualSnap(int iRealPlayHandle, PICTURE_TYPE enumType, out IntPtr pOutBuf, ref int iLength);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_PlayBackManualSnap(int iPlayBackHandle, PICTURE_TYPE enumType, out IntPtr pOutBuf, ref int iLength);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_GetPlayCtrlSystemTime(int iHandle, ref HPNET_PLAY_SYSTEM_TIME pstSystemTime);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_RealPlayZoomIn(int iHandle, int nRegionNum, IntPtr hPlayWnd, IntPtr pSrcRect, bool bEnable);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_PlayBackZoomIn(int iHandle, int nRegionNum, IntPtr hPlayWnd, IntPtr pSrcRect, bool bEnable);

        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_GetRealPlayPictureSize(int iHandle, ref int pWidth, ref int pHeight);
        [DllImport("HPNetSDK.dll", CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
        public static extern bool HPNet_GetPlayBackPictureSize(int iHandle, ref int pWidth, ref int pHeight);
    }
}
