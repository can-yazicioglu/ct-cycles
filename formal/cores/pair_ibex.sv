// Two copies of ibex_core in the configuration `opentitan` on the same memories, with the timing mode on from the start. Both get
// the same instructions in the same cycles. Only what they read from the registers and from the data memory may differ. The
// instruction cache may hold anything, the same for both. There are no interrupts, no debugger and no bus errors, and CHERIoT is
// off. The registers, the memories of the cache and the second copy that checks the first one are outside of ibex_core.
module pair import ibex_pkg::*; import ibex_cheriot_pkg::*; #(
  localparam int unsigned TagBits  = IC_TAG_SIZE + IC_TAG_ECC_SIZE,
  localparam int unsigned LineBits = (BUS_SIZE + IC_DATA_ECC_SIZE) * IC_LINE_BEATS
) (
  input  logic                clk, rst_n,
  input  logic                instr_gnt, instr_rvalid, data_gnt, data_rvalid, key_valid,
  input  logic [31:0]         instr_rdata, load1, load2,
  input  logic [31:0]         a1, b1, a2, b2,          // the two registers that an instruction reads, for each copy
  input  logic [TagBits-1:0]  tags  [IC_NUM_WAYS],
  input  logic [LineBits-1:0] lines [IC_NUM_WAYS],
  output logic                differ,      // the claim is that this never happens
  output logic                mode_on,     // the timing mode is on in both copies
  output logic                left_out,    // the first copy executes something that the claim leaves out
  output logic                apart,       // both runs do something that the claim leaves out
  output logic                on_course,   // both copies do the same things now, and go on where their instructions lead
  output logic                branches,    // the first copy goes on where a branch leads
  output logic                both_ways,   // it goes one way there and another way in the second copy
  output logic [31:0]         instruction, // in the decode stage of the first copy
  output logic [8:0]          control      // registers of the first copy that are tried in statements together with others
);
  logic [1:0] mode, branch, taken, branch_goes, jump_goes, waits, strays, access, other, ireq, dreq, dwe, irq, write, twrite, lwrite, key;
  logic [31:0] to_target [2], to_next [2], way [2], jump_to [2], goes_to [2], address [2], iaddr [2], daddr [2], ra [2], rb [2], word [2];
  logic [38:0] load [2], instr_word;
  logic [3:0] dbe [2], acts [2];
  logic requests;
  ibex_mubi_t busy [2];
  logic [IC_NUM_WAYS-1:0] treq [2], lreq [2];
  logic [IC_INDEX_W-1:0] taddr [2], laddr [2];
  logic [TagBits-1:0] tdata [2];
  logic [LineBits-1:0] ldata [2];
  assign ra[0] = a1;
  assign rb[0] = b1;
  assign ra[1] = a2;
  assign rb[1] = b2;
  prim_secded_inv_39_32_enc instr_check (.data_i(instr_rdata), .data_o(instr_word));
  prim_secded_inv_39_32_enc load1_check (.data_i(load1), .data_o(load[0]));
  prim_secded_inv_39_32_enc load2_check (.data_i(load2), .data_o(load[1]));

  // The memories answer in any later cycle, but only what was asked for. Up to 15 requests can wait, more than a core ever sends.
  logic [3:0] fetches, accesses;
  wire fetch_ok = instr_gnt && fetches != '1, fetched = instr_rvalid && fetches != 0;
  wire access_ok = data_gnt && accesses != '1, accessed = data_rvalid && accesses != 0;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) {fetches, accesses} <= '0;
    else begin
      fetches  <= fetches + 4'(ireq[0] && fetch_ok) - 4'(fetched);
      accesses <= accesses + 4'(dreq[0] && access_ok) - 4'(accessed);
    end

  for (genvar n = 0; n < 2; n++) begin : copy
    // The parameters are those that ibex_top gives to ibex_core for `opentitan`. One control has no branch target unit.
    ibex_core #(
      .BaseIsa(BaseIsaRV32IorCHERIoT), .RV32E(1'b0), .RV32M(RV32MSingleCycle), .RV32B(RV32BFull), .RV32ZC(RV32ZcaZcbZcmp),
      .BranchTargetALU(`BRANCH_TARGET_UNIT), .WritebackStage(1'b1), .BranchPredictor(1'b0), .ICache(1'b1), .ICacheECC(1'b1),
      .ICacheTweakInfection(1'b1), .BusSizeECC(BUS_SIZE + IC_DATA_ECC_SIZE), .TagSizeECC(TagBits), .LineSizeECC(LineBits),
      .DbgTriggerEn(1'b1), .DbgHwBreakNum(4), .SecureIbex(1'b1), .ResetAll(1'b1), .DummyInstructions(1'b1), .RegFileECC(1'b0),
      .RegFileDataWidth(32), .RegFileCapEccWidth(REGCAP_W), .MemECC(1'b1), .MemDataWidth(39), .PMPEnable(1'b1),
      .PMPGranularity(0), .PMPNumRegions(16), .MHPMCounterNum(2), .MHPMCounterWidth(32)
    ) core (
      .clk_i(clk), .rst_ni(rst_n), .hart_id_i('0), .boot_addr_i('0), .cheriot_enable_i(IbexMuBiOff), .fetch_enable_i(IbexMuBiOn),
      .mcounteren_writable_i(IbexMuBiOn),
      .instr_req_o(ireq[n]), .instr_gnt_i(fetch_ok), .instr_rvalid_i(fetched), .instr_addr_o(iaddr[n]),
      .instr_rdata_i(instr_word), .instr_err_i(1'b0),
      .data_req_o(dreq[n]), .data_gnt_i(access_ok), .data_rvalid_i(accessed), .data_we_o(dwe[n]), .data_be_o(dbe[n]),
      .data_addr_o(daddr[n]), .data_rdata_i(load[n]), .data_tag_i(1'b0), .data_err_i(1'b0), .data_wdata_o(), .data_tag_o(),
      .rf_rdata_a_ecc_i(ra[n]), .rf_rdata_b_ecc_i(rb[n]), .rf_rcap_a_ecc_i('0), .rf_rcap_b_ecc_i('0), .rf_we_wb_o(write[n]),
      .rf_raddr_a_o(), .rf_raddr_b_o(), .rf_waddr_wb_o(), .rf_wdata_wb_ecc_o(), .rf_wcap_ecc_wb_o(), .dummy_instr_id_o(),
      .dummy_instr_wb_o(),
      .ic_tag_req_o(treq[n]), .ic_tag_write_o(twrite[n]), .ic_tag_addr_o(taddr[n]), .ic_tag_wdata_o(tdata[n]), .ic_tag_rdata_i(tags),
      .ic_data_req_o(lreq[n]), .ic_data_write_o(lwrite[n]), .ic_data_addr_o(laddr[n]), .ic_data_wdata_o(ldata[n]),
      .ic_data_rdata_i(lines), .ic_scr_key_valid_i(key_valid), .ic_scr_key_req_o(key[n]),
      .irq_software_i(1'b0), .irq_timer_i(1'b0), .irq_external_i(1'b0), .irq_fast_i('0), .irq_nm_i(1'b0), .irq_pending_o(irq[n]),
      .debug_req_i(1'b0), .crash_dump_o(), .double_fault_seen_o(), .alert_major_internal_o(), .alert_major_bus_o(),
      .alert_minor_o(), .core_busy_o(busy[n]),
      .s_mode(mode[n]), .s_instruction(word[n]), .s_branch(branch[n]), .s_taken(taken[n]), .s_to_target(to_target[n]),
      .s_to_next(to_next[n]), .s_jump_to(jump_to[n]), .s_branch_goes(branch_goes[n]), .s_jump_goes(jump_goes[n]),
      .s_goes_to(goes_to[n]), .s_waits(waits[n]), .s_access(access[n]), .s_address(address[n]), .s_other(other[n]));

    // A core has to go on where its instruction leads, and not before the instruction has its registers.
    assign way[n] = taken[n] ? to_target[n] : to_next[n];
    assign strays[n] = !other[n] && (branch_goes[n] && (waits[n] || goes_to[n] != way[n])
                                     || jump_goes[n] && (waits[n] || goes_to[n] != jump_to[n]));
    assign acts[n] = {branch_goes[n], jump_goes[n], access[n], other[n]};
  end

  assign instruction = word[0];
  assign control = {word[0][25], word[0][14:12], word[0][6:2]};  // what kind of instruction is in the decode stage
  assign mode_on = &mode;
  assign left_out = other[0];
  // Only what both do in the same cycle can take a run out of the claim. If one does it alone, this is a difference in time. Even
  // in the cycle in which the paths part, both have to send a request or none.
  assign on_course = acts[0] == acts[1] && strays == '0;
  assign requests = ireq[0] == ireq[1] && dreq[0] == dreq[1] && treq[0] == treq[1] && lreq[0] == lreq[1] && key[0] == key[1];
  assign apart = on_course && (|other || requests && (|branch_goes && way[0] != way[1] || |jump_goes && jump_to[0] != jump_to[1]
                                                      || |access && address[0] != address[1]));
  assign differ = !on_course || !apart && (!requests || ireq[0] && iaddr[0] != iaddr[1]
                             || dreq[0] && {daddr[0], dwe[0], dbe[0]} != {daddr[1], dwe[1], dbe[1]}
                             || |treq[0] && {taddr[0], twrite[0]} != {taddr[1], twrite[1]}
                             || |treq[0] && twrite[0] && tdata[0] != tdata[1]
                             || |lreq[0] && {laddr[0], lwrite[0]} != {laddr[1], lwrite[1]}
                             || |lreq[0] && lwrite[0] && ldata[0] != ldata[1]
                             || write[0] != write[1] || |irq || busy[0] != IbexMuBiOn || busy[1] != IbexMuBiOn);
  assign branches = !apart && branch[0] && branch_goes[0];
  assign both_ways = branches && taken[0] != taken[1];
endmodule
