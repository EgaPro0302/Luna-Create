// Single bounded HTTP request on a local llama.cpp Unix socket. No shell, no TCP.
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
#include <chrono>
#include <cstring>
#include <iostream>
#include <string>
int main(int argc,char** argv){
    using clock=std::chrono::steady_clock;
    sockaddr_un addr{};
    addr.sun_family=AF_UNIX;
    if(argc!=2 || strlen(argv[1])>=sizeof(addr.sun_path)) return 2;
    strcpy(addr.sun_path,argv[1]);
    int fd=socket(AF_UNIX,SOCK_STREAM,0);
    timeval timeout{30,0};
    if(fd<0 || setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&timeout,sizeof timeout) ||
       setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&timeout,sizeof timeout) ||
       connect(fd,reinterpret_cast<sockaddr*>(&addr),sizeof addr)) return 3;
    std::string body;
    if(!std::getline(std::cin,body) || body.size()>4096) return 4;
    std::string req="POST /completion HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\nContent-Type: application/json\r\nContent-Length: "
        +std::to_string(body.size())+"\r\n\r\n"+body;
    auto start=clock::now();
    for(size_t offset=0;offset<req.size();){
        auto n=send(fd,req.data()+offset,req.size()-offset,MSG_NOSIGNAL);
        if(n<=0) return 5;
        offset+=n;
    }
    std::string response;
    char chunk[4096];
    while(response.size()<262144){
        auto n=recv(fd,chunk,sizeof chunk,0);
        if(n<0 || clock::now()-start>std::chrono::seconds(40)) return 6;
        if(!n) break;
        response.append(chunk,n);
    }
    close(fd);
    auto split=response.find("\r\n\r\n");
    if(split==std::string::npos || response.find("HTTP/1.1 200") || response.size()>=262144) return 7;
    std::cout<<response.substr(split+4);
}
