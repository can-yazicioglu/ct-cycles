// Two copies of cv32e40s_core on the same memories, with the timing mode and PC hardening on after the reset. Both get the same
// instructions in the same cycles. Only loaded values may differ, and so may everything that the program computes from them.
// There are no interrupts, no debugger and no bus errors. As everywhere here, the core is built without its debug support.
module pair import cv32e40s_pkg::*; (
  input  logic        clk, rst_n,
  input  logic        instr_gnt, instr_rvalid, data_gnt, data_rvalid,
  input  logic [31:0] instr_rdata, load1, load2,
  output logic        differ,      // the claim is that this never happens
  output logic        mode_on,     // the timing mode is on in both copies
  output logic        left_out,    // the first copy executes something that the claim leaves out
  output logic        apart,       // both runs do something that the claim leaves out
  output logic        on_course,   // both copies do the same things now, and go on where their instructions lead
  output logic        in_step,     // both dividers are done after the same number of cycles
  output logic        same_ways,   // the two addresses to which a branch can lead are the same in both copies
  output logic        branches,    // the first copy goes on where a branch leads
  output logic        both_ways,   // it goes one way there and another way in the second copy
  output logic        other_steps, // both copies divide, and their dividers do different steps
  output logic [1:0]  control      // registers of the first copy that are tried in statements together with others
);
  logic [1:0] mode, branch, taken, branch_goes, jump_goes, waits, strays, access, other, ireq, dreq, dwe, sleep, fits;
  logic [31:0] to_target [2], to_next [2], way [2], jump_to [2], goes_to [2], address [2], iaddr [2], daddr [2], load [2];
  logic [31:0] divisor [2];
  logic [5:0] count [2], shift [2], left [2];
  logic [1:0] divider [2], in_execute, divides, with_sign;
  logic [3:0] dbe [2], acts [2];
  logic requests;
  assign load[0] = load1;
  assign load[1] = load2;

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
    cv32e40s_core #(.DEBUG(1'b0)) core (
      .clk_i(clk), .rst_ni(rst_n), .scan_cg_en_i(1'b0), .fetch_enable_i(1'b1),
      .boot_addr_i(32'h0010_0080), .mtvec_addr_i(32'h0010_0000), .dm_exception_addr_i('0), .dm_halt_addr_i('0), .mhartid_i('0),
      .mimpid_patch_i('0),
      .instr_req_o(ireq[n]), .instr_gnt_i(fetch_ok), .instr_rvalid_i(fetched), .instr_addr_o(iaddr[n]),
      .instr_rdata_i(instr_rdata), .instr_err_i(1'b0), .instr_gntpar_i(~fetch_ok), .instr_rvalidpar_i(~fetched),
      .instr_rchk_i('0), .instr_memtype_o(), .instr_prot_o(), .instr_dbg_o(), .instr_reqpar_o(), .instr_achk_o(),
      .data_req_o(dreq[n]), .data_gnt_i(access_ok), .data_rvalid_i(accessed), .data_addr_o(daddr[n]), .data_be_o(dbe[n]),
      .data_we_o(dwe[n]), .data_rdata_i(load[n]), .data_err_i(1'b0), .data_gntpar_i(~access_ok), .data_rvalidpar_i(~accessed),
      .data_rchk_i('0), .data_wdata_o(), .data_memtype_o(), .data_prot_o(), .data_dbg_o(), .data_reqpar_o(), .data_achk_o(),
      .irq_i('0), .wu_wfe_i(1'b0), .clic_irq_i(1'b0), .clic_irq_id_i('0), .clic_irq_level_i('0), .clic_irq_priv_i('0),
      .clic_irq_shv_i(1'b0), .fencei_flush_ack_i(1'b1), .debug_req_i(1'b0), .mcycle_o(), .fencei_flush_req_o(), .alert_minor_o(),
      .alert_major_o(), .debug_havereset_o(), .debug_running_o(), .debug_halted_o(), .debug_pc_valid_o(), .debug_pc_o(),
      .core_sleep_o(sleep[n]),
      .s_mode(mode[n]), .s_branch(branch[n]), .s_taken(taken[n]), .s_to_target(to_target[n]), .s_to_next(to_next[n]),
      .s_jump_to(jump_to[n]), .s_branch_goes(branch_goes[n]), .s_jump_goes(jump_goes[n]), .s_goes_to(goes_to[n]),
      .s_waits(waits[n]), .s_access(access[n]), .s_address(address[n]), .s_in_execute(in_execute[n]), .s_divides(divides[n]), .s_with_sign(with_sign[n]),
      .s_divisor(divisor[n]), .s_divider(divider[n]), .s_count(count[n]), .s_other(other[n]));

    // A core has to go on where its instruction leads, and not before the instruction has its registers.
    assign way[n] = taken[n] ? to_target[n] : to_next[n];
    assign strays[n] = !other[n] && (branch_goes[n] && goes_to[n] != way[n]
                                     || jump_goes[n] && (waits[n] || goes_to[n] != jump_to[n]));
    assign acts[n] = {branch_goes[n], jump_goes[n], access[n], other[n]};

    // A division takes as many steps as its divisor needs, the number of its leading zeros, or ones after the sign, and one more.
    // With the mode on, empty steps follow until 33 are over. So `left` steps are left.
    always_comb begin
      automatic logic [31:0] bits = with_sign[n] && divisor[n][31] ? {~divisor[n][30:0], 1'b1} : divisor[n];
      shift[n] = 6'd32;
      for (int k = 0; k < 32; k++) if (bits[k]) shift[n] = 6'd31 - 6'(k);
      fits[n] = 1'b1;
      case (divider[n])
        DIV_DIVIDE: begin left[n] = 6'd33 - shift[n] + count[n]; fits[n] = shift[n] <= 32 && count[n] <= shift[n]; end
        DIV_DUMMY:  begin left[n] = count[n] + 6'd1;             fits[n] = count[n] < 32; end
        DIV_FINISH: left[n] = '0;
        default:    left[n] = '1;
      endcase
    end
  end

  assign control = {in_execute[0], divides[0]};
  assign mode_on = &mode;
  assign left_out = other[0];
  assign same_ways = !(&branch) || to_target[0] == to_target[1] && to_next[0] == to_next[1];
  // Only what both do in the same cycle can take a run out of the claim. If one does it alone, this is a difference in time. Even
  // in the cycle in which the paths part, both have to send a request or none.
  assign on_course = acts[0] == acts[1] && strays == '0;
  assign requests = ireq[0] == ireq[1] && dreq[0] == dreq[1];
  assign apart = on_course && (|other || requests && (|branch_goes && way[0] != way[1] || |jump_goes && jump_to[0] != jump_to[1]
                                                      || |access && address[0] != address[1]));
  assign in_step = &fits && left[0] == left[1];
  assign differ = !on_course || |branch_goes && !same_ways || !apart && (!requests || ireq[0] && iaddr[0] != iaddr[1]
                             || dreq[0] && {daddr[0], dwe[0], dbe[0]} != {daddr[1], dwe[1], dbe[1]} || |sleep);
  assign branches = !apart && branch[0] && branch_goes[0];
  assign both_ways = branches && taken[0] != taken[1];
  assign other_steps = !apart && divider[0] != divider[1] && divider[0] != DIV_IDLE && divider[1] != DIV_IDLE;
endmodule
