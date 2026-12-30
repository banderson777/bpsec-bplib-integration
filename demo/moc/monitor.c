/* SPDX-License-Identifier: Apache-2.0
 * Local DTNFSW monitor. Only NOOP and SEND_STORAGE_HK enter the Software Bus.
 * Build with the native mission flags, never expose this lab socket off-host. */
#include "cfe.h"
#include "bpnode_msgids.h"
#include <arpa/inet.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

/* Run the control center monitor for the configured scenario. */
void Moc_Main(void);
/* Run the control center monitor for the configured scenario. */
void Moc_Main(void)
{
    uint32 run = CFE_ES_RunStatus_APP_RUN;
    CFE_SB_PipeId_t pipe;
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK),
                               .sin_port = htons(1234)};
    int fd = socket(AF_INET, SOCK_DGRAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (fd < 0 || bind(fd, (struct sockaddr *)&addr, sizeof(addr)) != 0 ||
        CFE_SB_CreatePipe(&pipe, 8, "MOC_STORAGE") != CFE_SUCCESS ||
        CFE_SB_Subscribe(CFE_SB_ValueToMsgId(BPNODE_STORAGE_HK_TLM_MID), pipe) != CFE_SUCCESS)
    {
        fprintf(stderr, "MOC initialization failed\n");
        if (fd >= 0) close(fd);
        CFE_ES_ExitApp(CFE_ES_RunStatus_APP_ERROR);
        return;
    }
    addr.sin_port = htons(2234);
    fprintf(stderr, "MOC monitor ready\n");
    while (CFE_ES_RunLoop(&run))
    {
        unsigned char input[9];
        ssize_t n = recv(fd, input, sizeof(input), 0);
        if (n == 8 && input[0] == 0x18 && input[1] == 0x38 && (input[2] & 0xc0) == 0xc0 &&
            input[4] == 0 && input[5] == 1 && (input[6] == 0 || input[6] == 44))
        {
            unsigned char check = 0;
            for (int k = 0; k < 8; ++k) check ^= input[k];
            CFE_MSG_CommandHeader_t cmd = {0};
            if (check == 0xff &&
                CFE_MSG_Init(&cmd.Msg, CFE_SB_ValueToMsgId(BPNODE_CMD_MID), sizeof(cmd)) == CFE_SUCCESS &&
                CFE_MSG_SetFcnCode(&cmd.Msg, input[6]) == CFE_SUCCESS &&
                CFE_MSG_GenerateChecksum(&cmd.Msg) == CFE_SUCCESS &&
                CFE_SB_TransmitMsg(&cmd.Msg, false) == CFE_SUCCESS)
            {
                /* The host demo runs without SCH_LAB. Wake its command pipe on demand. */
                CFE_MSG_CommandHeader_t wake = {0};
                if (CFE_MSG_Init(&wake.Msg, CFE_SB_ValueToMsgId(BPNODE_WAKEUP_MID), sizeof(wake)) == CFE_SUCCESS &&
                    CFE_SB_TransmitMsg(&wake.Msg, true) == CFE_SUCCESS)
                    fprintf(stderr, "MOC accepted FC %u\n", input[6]);
            }
        }
        CFE_SB_Buffer_t *msg = NULL;
        if (CFE_SB_ReceiveBuffer(&msg, pipe, 50) == CFE_SUCCESS)
        {
            size_t len = 0;
            unsigned char packet[72];
            if (CFE_MSG_GetSize(&msg->Msg, &len) == CFE_SUCCESS && len == sizeof(packet))
            {
                memcpy(packet, msg, len);
                packet[0] = 0x08;
                packet[1] = 0x3a;
                if (sendto(fd, packet, len, 0, (struct sockaddr *)&addr, sizeof(addr)) != (ssize_t)len)
                    fprintf(stderr, "MOC telemetry write failed\n");
            }
            else fprintf(stderr, "MOC unexpected telemetry size %zu\n", len);
        }
    }
    close(fd);
    CFE_ES_ExitApp(run);
}
