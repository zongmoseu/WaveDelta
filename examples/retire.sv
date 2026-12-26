// SPDX-License-Identifier: MIT
// A tiny sequential writeback stream. NOT an ISA model.
// The producer must keep the same transaction until ready && valid.
`ifdef STALL
  `timescale 1ns/1ps
`else
  `timescale 1ns/1ns
`endif
module retire;
  reg clk=0, reset=1;
  reg [7:0] step=0;
  reg [5:0] index=0;
  reg repeated=0;
  wire valid=!reset && index<40;
`ifdef STALL
  always #7 clk=~clk;
  wire ready=step%5!=1 && step%7!=3;
`else
  always #5 clk=~clk;
  wire ready=1'b1;
`endif
  wire [15:0] pc=16'h0200+{9'b0,index,1'b0};
  wire [2:0] rd=index[2:0];
  wire [15:0] computed=(16'h1a07*index)+16'h2100;
`ifdef FAULT
  wire [15:0] data=computed ^ (index==7 ? 16'h0020 : index==29 ? 16'h1080 : 0);
`else
  wire [15:0] data=computed;
`endif
  always @(posedge clk) begin
    step<=step+1;
    if(step==2)reset<=0;
    if(valid&&ready)begin
`ifdef FAULT
      if(index==11)index<=index+2;               // lose PC 0218
      else if(index==23&&!repeated)repeated<=1; // duplicate PC 022e
      else index<=index+1;
`else
      index<=index+1;
`endif
    end
    if(step==90)begin
      if(index!=40)$fatal(1,"stream did not finish");
      $finish;
    end
  end
  initial begin
    $dumpfile("trace.vcd");
    $dumpvars(0,retire);
  end
endmodule
