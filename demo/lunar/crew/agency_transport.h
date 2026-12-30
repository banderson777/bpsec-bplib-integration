// SPDX-License-Identifier: Apache-2.0
// Directed scenario transports. TCPCLv4 keeps its own negotiated session.
// Packet services use connected loopback datagrams as the SDU provider.
#include "bplib_ltp_cla.h"
#include "bplib_epp_cla.h"
#include "bplib_spp_cla.h"
#include <sys/time.h>

enum { TCPCL, UDPCL, STCP, MTCP, SPP, EPP, LTP, LTP_EPP };
/* Keep the agency peer's transport state across exchanges. */
typedef struct {
    Byte kind;
    int fd;
    unsigned seq, engine;
    uint16_t port;
    BP_LtpRx *rx;
} AgencyLink;

/* Close the selected agency link at shutdown. */
static void agency_close(AgencyLink *a)
{
    if (a->rx) BP_LtpClose(a->rx);
    if (a->kind && a->kind < LTP) close(a->fd);
}

/* Transmit one record over the agency link. */
static bool agency_send(AgencyLink *a, Link *tcp, const Byte *data, size_t n)
{
    if (!a->kind) return tcp && transmit(tcp,data,n);
    if (a->kind >= LTP) {
        BP_LtpOptions options = BP_LTP_DEFAULTS;
        return BP_LtpTransfer(a->kind==LTP_EPP,"127.0.0.1",a->port,a->engine,
                              data,n,&options,NULL,NULL)==0;
    }
    if (n > LIMIT) return false;
    Byte packet[LIMIT+8];
    size_t header = 0;
    switch (a->kind) {
    case UDPCL: break;
    case SPP:
        if (!BP_SppEncode(packet,sizeof packet,42,0,a->seq,data,n)) return false;
        a->seq = (a->seq+1)%16384;
        header = 6;
        break;
    case EPP:
        header = BP_EppHeader(packet,BP_EPP_BUNDLE,n);
        if (!header) return false;
        break;
    case STCP:
        packet[0] = packet[1] = 0;
        put16(packet+2,n);
        header = 4;
        break;
    case MTCP:
        header = arg(packet,64,n)-packet;
        break;
    default: return false;
    }
    if (a->kind!=SPP) memcpy(packet+header,data,n);
    return send(a->fd,packet,n+header,MSG_NOSIGNAL)==(ssize_t)(n+header);
}

/* Read one record from the agency link. */
static size_t agency_recv(AgencyLink *a, Link *tcp, Byte *data, size_t cap)
{
    if (!a->kind) return tcp ? receive_link(tcp,data,cap) : 0;
    if (a->kind >= LTP) {
        for (int k=0; k<40; k++) {
            int n = BP_LtpPollBurst(a->rx,data,cap);
            if (n<0) return 0;
            if (n>0) {
                // LTP block receipt only. BP validation and custody follow.
                BP_LtpFinish(a->rx,1);
                return n;
            }
            if (BP_LtpWait(a->rx,100)<0) return 0;
        }
        return 0;
    }
    Byte packet[LIMIT+8];
    if (a->kind==STCP || a->kind==MTCP) {
        if (recv(a->fd,packet,1,MSG_WAITALL)!=1) return 0;
        if (a->kind==STCP ? packet[0]!=0 : (packet[0]!=0x58 && packet[0]!=0x59)) return 0;
        int len = a->kind==STCP ? 3 : packet[0]==0x58 ? 1 : 2;
        if (recv(a->fd,packet+1,len,MSG_WAITALL)!=len || (len==3 && packet[1])) return 0;
        size_t n = len==1 ? packet[1] : get16(packet+len-1);
        return n && n<=cap && recv(a->fd,data,n,MSG_WAITALL)==(ssize_t)n ? n : 0;
    }
    ssize_t size = recv(a->fd,packet,sizeof packet,MSG_TRUNC);
    if (size<=0 || (size_t)size>sizeof packet) return 0;
    size_t n = size;
    const Byte *payload = packet;
    if (a->kind==SPP) {
        unsigned sequence;
        n = BP_SppDecode(packet,size,42,0,&sequence,&payload);
        if (!n || sequence!=a->seq) return 0;
        a->seq = (a->seq+1)%16384;
    } else if (a->kind==EPP) {
        size_t offset = BP_EppOffset(packet,size,BP_EPP_BUNDLE);
        if (!offset || offset>=n) return 0;
        payload += offset;
        n -= offset;
    }
    if (n>cap) return 0;
    memcpy(data,payload,n);
    return n;
}
